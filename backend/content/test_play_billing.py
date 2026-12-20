from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from content.models import AppUser
from content.play_billing import (
    PlayBillingError,
    PlaySubscription,
    apply_play_premium_sync,
    verify_play_subscription,
)


def _user(**kwargs):
    defaults = dict(
        google_sub="play-user-1",
        email="play@test.com",
        display_name="Play User",
        api_token="play-token-1",
    )
    defaults.update(kwargs)
    return AppUser.objects.create(**defaults)


class VerifyPlaySubscriptionTests(TestCase):
    def test_empty_token_rejected(self):
        with self.assertRaises(PlayBillingError) as ctx:
            verify_play_subscription("")
        self.assertEqual(ctx.exception.code, "purchase_token_required")

    def test_subscriptionsv2_active(self):
        expiry = timezone.now() + timedelta(days=20)

        def fetch(_url):
            return {
                "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
                "lineItems": [
                    {
                        "productId": "kpss_premium_yearly",
                        "expiryTime": expiry.isoformat(),
                    }
                ],
            }

        sub = verify_play_subscription("tok-1", fetcher=fetch)
        self.assertEqual(sub.product_id, "kpss_premium_yearly")
        self.assertIsNotNone(sub.expires_at)

    def test_expired_rejected(self):
        expiry = timezone.now() - timedelta(days=1)

        def fetch(_url):
            return {
                "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
                "lineItems": [
                    {
                        "productId": "kpss_premium_monthly",
                        "expiryTime": expiry.isoformat(),
                    }
                ],
            }

        with self.assertRaises(PlayBillingError) as ctx:
            verify_play_subscription("tok-exp", fetcher=fetch)
        self.assertEqual(ctx.exception.code, "play_expired")


class ApplyPlayPremiumSyncTests(TestCase):
    def test_grant_requires_token_when_configured_off_unverified(self):
        user = _user()
        with self.assertRaises(PlayBillingError) as ctx:
            apply_play_premium_sync(
                user,
                wants_premium=True,
                product_id="kpss_premium_yearly",
                purchase_token="",
            )
        self.assertIn(ctx.exception.code, {"purchase_token_required", "play_not_configured"})
        user.refresh_from_db()
        self.assertFalse(user.is_premium)

    def test_grant_with_verified_token(self):
        user = _user()
        expiry = timezone.now() + timedelta(days=30)

        def fake_verify(token, product_id=""):
            self.assertEqual(token, "real-token")
            return PlaySubscription(
                product_id="kpss_premium_yearly",
                expires_at=expiry,
                state="SUBSCRIPTION_STATE_ACTIVE",
            )

        apply_play_premium_sync(
            user,
            wants_premium=True,
            product_id="kpss_premium_monthly",
            purchase_token="real-token",
            verify=fake_verify,
        )
        user.refresh_from_db()
        self.assertTrue(user.is_premium)
        self.assertEqual(user.premium_product_id, "kpss_premium_yearly")
        self.assertTrue(user.is_yearly_premium)

    def test_revoke_keeps_panel_grant(self):
        user = _user(
            is_premium=True,
            premium_grant_note="hediye",
            premium_product_id="kpss_premium_yearly",
        )
        apply_play_premium_sync(user, wants_premium=False)
        user.refresh_from_db()
        self.assertTrue(user.is_premium)
        self.assertEqual(user.premium_grant_note, "hediye")

    def test_revoke_clears_play_premium(self):
        user = _user(
            is_premium=True,
            premium_product_id="kpss_premium_monthly",
        )
        apply_play_premium_sync(user, wants_premium=False)
        user.refresh_from_db()
        self.assertFalse(user.is_premium)
        self.assertEqual(user.premium_product_id, "")

    @override_settings(PLAY_BILLING_ALLOW_UNVERIFIED=True)
    def test_unverified_studio_path(self):
        user = _user()
        expiry = timezone.now() + timedelta(days=10)
        apply_play_premium_sync(
            user,
            wants_premium=True,
            product_id="kpss_premium_monthly",
            purchase_token="",
            client_expires_at=expiry.isoformat(),
        )
        user.refresh_from_db()
        self.assertTrue(user.is_premium)
        self.assertEqual(user.premium_product_id, "kpss_premium_monthly")


class PremiumSyncApiTests(TestCase):
    def setUp(self):
        self.user = _user()

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.user.api_token}"}

    def test_unauthenticated(self):
        url = reverse("premium-sync")
        response = self.client.post(url, {"isPremium": True}, content_type="application/json")
        self.assertEqual(response.status_code, 401)

    @patch("content.views.apply_play_premium_sync")
    def test_verified_grant_returns_profile(self, apply_mock):
        def _apply(user, **kwargs):
            user.is_premium = True
            user.premium_product_id = "kpss_premium_yearly"
            user.save(update_fields=["is_premium", "premium_product_id", "updated_at"])

        apply_mock.side_effect = _apply
        url = reverse("premium-sync")
        response = self.client.post(
            url,
            {
                "isPremium": True,
                "productId": "kpss_premium_yearly",
                "purchaseToken": "abc",
            },
            content_type="application/json",
            **self._auth(),
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["isPremium"])
        self.assertTrue(body["isYearlyPremium"])
        apply_mock.assert_called_once()
        self.assertEqual(apply_mock.call_args.kwargs["purchase_token"], "abc")
