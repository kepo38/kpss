import 'package:kpss_akademi/widgets/formatted_text.dart';

void main() {
  const src = r'''Çözüm Adımları10.06.2024 Sonu:Tarihi geçmeyen 27 yumurta ertesi güne kalır.Tarihi geçen 6 yumurta çöpe atılır.11.06.2024 Başlangıcı ve Ayrımı:Güne kalan 27 yumurta ile başlanır.Bu yumurtalar ikiye ayrılır: \((3x + y) + 5 = 27\)Buradan denklem: \(3x + y = 22\) elde edilir.Tarihi geçen 5 yumurta atılınca geriye \(3x + y\) (yani 22) yumurta kalır.12.06.2024 Ayrımı:Güne kalan 22 yumurta ile başlanır.Bu yumurtalar ikiye ayrılır: \(14 + 2y = 22\)\(2y = 8 \implies \mathbf{y = 4}\) bulunur.\(x\) Değerinin Bulunması:\(3x + y = 22\) denkleminde \(y = 4\) yazılır.\(3x + 4 = 22 \implies 3x = 18 \implies \mathbf{x = 6}\) bulunur.Sonuç:\(x \cdot y = 6 \cdot 4 = \mathbf{24}\) olur:''';

  print('=== RAW ===');
  print(src);
  print('\n=== normalizeLatex ===');
  print(FormattedText.normalizeLatex(src));
  print('\n=== normalizeForSolutionDisplay ===');
  print(FormattedText.normalizeForSolutionDisplay(src));
  print('\n=== prepareSolutionText ===');
  print(FormattedText.prepareSolutionText(src));
}
