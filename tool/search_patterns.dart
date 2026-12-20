import 'dart:io';

void main() {
  final root = Directory('D:/HEDEFKAMU');
  final out = StringBuffer();

  bool dartFile(File f) => f.path.endsWith('.dart');
  bool inLib(File f) => f.path.contains('${Platform.pathSeparator}lib${Platform.pathSeparator}');

  final dartFiles = root
      .listSync(recursive: true)
      .whereType<File>()
      .where(dartFile)
      .where((f) => !f.path.contains('${Platform.pathSeparator}.dart_tool${Platform.pathSeparator}'))
      .where((f) => !f.path.contains('${Platform.pathSeparator}build${Platform.pathSeparator}'))
      .toList();

  out.writeln('=== 1.0.0 in lib/ ===');
  for (final f in dartFiles.where(inLib)) {
    final lines = f.readAsLinesSync();
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].contains('1.0.0')) {
        out.writeln('${f.path}:${i + 1}:${lines[i].trim()}');
      }
    }
  }

  out.writeln('\n=== app_config_service / AppConfigService ===');
  for (final f in dartFiles) {
    final lines = f.readAsLinesSync();
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].contains('app_config_service') || lines[i].contains('AppConfigService')) {
        out.writeln('${f.path}:${i + 1}:${lines[i].trim()}');
      }
    }
  }

  out.writeln('\n=== mobile-ui API ===');
  for (final f in dartFiles) {
    final lines = f.readAsLinesSync();
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].contains('mobile-ui') || lines[i].contains('mobile_ui') || lines[i].contains('mobileUi')) {
        out.writeln('${f.path}:${i + 1}:${lines[i].trim()}');
      }
    }
  }

  out.writeln('\n=== test files ===');
  for (final f in dartFiles) {
    if (f.path.contains('${Platform.pathSeparator}test${Platform.pathSeparator}') ||
        f.path.split(Platform.pathSeparator).last.contains('test')) {
      out.writeln(f.path);
    }
  }

  out.writeln('\n=== Dialog dismiss patterns ===');
  final dismissPatterns = [
    'Şimdi Değil',
    'Simdi Degil',
    'Daha Sonra',
    'dismissWrongNotebook',
    'showDialog',
    'AlertDialog',
    'barrierDismissible',
  ];
  for (final f in dartFiles) {
    final lines = f.readAsLinesSync();
    for (var i = 0; i < lines.length; i++) {
      if (dismissPatterns.any((p) => lines[i].contains(p))) {
        out.writeln('${f.path}:${i + 1}:${lines[i].trim()}');
      }
    }
  }

  out.writeln('\n=== SharedPreferences dismiss/session/persistent ===');
  final prefPatterns = [
    'SharedPreferences',
    'sessionDismiss',
    '_sessionDismiss',
    'dismiss',
    'dontShow',
    'neverShow',
    'skipUntil',
    'persistent',
  ];
  for (final f in dartFiles) {
    final lines = f.readAsLinesSync();
    for (var i = 0; i < lines.length; i++) {
      if (prefPatterns.any((p) => lines[i].contains(p))) {
        out.writeln('${f.path}:${i + 1}:${lines[i].trim()}');
      }
    }
  }

  File('D:/HEDEFKAMU/_search_results.txt').writeAsStringSync(out.toString());
  print('done ${dartFiles.length} files');
}
