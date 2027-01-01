from pathlib import Path

p = Path("app/main.py")
s = p.read_text(encoding="utf-8")

def replace_once(old, new, count=1):
    global s
    found = s.count(old)
    if found != count:
        raise SystemExit(f"Patch mismatch: expected {count}, found {found}: {old[:80]!r}")
    s = s.replace(old, new, count)

replace_once("VERSION = '0.8.0-Android'", "VERSION = '0.8.1-Android'")
replace_once("FONT = os.path.join(ROOT,'assets','fonts','NotoSansArabic-Regular.ttf')",
             "FONT = os.path.join(ROOT,'assets','fonts','DejaVuSans.ttf')")

old_import = '\n'.join([
    'try:',
    '    import arabic_reshaper',
    '    from bidi.algorithm import get_display',
    "    def shape_fa(s): return get_display(arabic_reshaper.reshape(str(s or '')))",
    'except Exception:',
    "    def shape_fa(s): return str(s or '')"
])
new_import = '\n'.join([
    '# Persian text shaping is mandatory; do not silently display disconnected RTL text.',
    'try:',
    '    import arabic_reshaper',
    '    from bidi.algorithm import get_display',
    'except Exception as exc:',
    '    raise RuntimeError(',
    "        'Persian RTL support is unavailable; arabic-reshaper and python-bidi are required.'",
    '    ) from exc',
    '',
    'def shape_fa(s):',
    "    value = str(s or '')",
    '    if not value:',
    '        return value',
    '    return get_display(arabic_reshaper.reshape(value))'
])
replace_once(old_import, new_import)

needle = 'class DrawSurface(Widget):'
spinner_class = '\n'.join([
    'class FSpinner(Spinner):',
    '    """Persian-aware Spinner; display shaped RTL text and retain raw values."""',
    '    def __init__(self, **kw):',
    "        raw_values = list(kw.get('values', []))",
    "        raw_text = str(kw.get('text', '') or '')",
    '        self._raw_by_display = {shape_fa(v): v for v in raw_values}',
    '        self._raw_by_display[shape_fa(raw_text)] = raw_text',
    "        kw['values'] = [shape_fa(v) for v in raw_values]",
    "        kw['text'] = shape_fa(raw_text)",
    "        kw.setdefault('font_name', FONT if os.path.isfile(FONT) else 'Roboto')",
    "        kw.setdefault('option_cls', FButton)",
    '        super().__init__(**kw)',
    '',
    '    def set_raw_values(self, values):',
    '        raw_values = list(values or [])',
    '        self._raw_by_display.update({shape_fa(v): v for v in raw_values})',
    '        self.values = [shape_fa(v) for v in raw_values]',
    '',
    '    @property',
    '    def raw_text(self):',
    '        return self._raw_by_display.get(self.text, self.text)',
    '',
    '    @raw_text.setter',
    '    def raw_text(self, value):',
    "        value = str(value or '')",
    '        self._raw_by_display[shape_fa(value)] = value',
    '        self.text = shape_fa(value)',
    '',
    ''
])
if s.count(needle) != 1:
    raise SystemExit("Cannot locate FSpinner insertion point")
s = s.replace(needle, spinner_class + needle, 1)

s = s.replace("=Spinner(", "=FSpinner(")
s = s.replace(";family=Spinner(", ";family=FSpinner(")
s = s.replace(";weight=Spinner(", ";weight=FSpinner(")
s = s.replace(";color=Spinner(", ";color=FSpinner(")
s = s.replace("w=Spinner(", "w=FSpinner(")
s = s.replace("cat=Spinner(", "cat=FSpinner(")

for name in ("cat", "mat", "duct", "sub"):
    s = s.replace(f"self.{name}.text", f"self.{name}.raw_text")
s = s.replace("family.text", "family.raw_text")
s = s.replace("weight.text", "weight.raw_text")
s = s.replace("color.text", "color.raw_text")
s = s.replace("cat.text", "cat.raw_text")

s = s.replace(
    "widget=self.form[key];widget.values=options\n                if widget.text not in options:widget.text=options[0] if options else ''",
    "widget=self.form[key];widget.set_raw_values(options)\n                if widget.raw_text not in options:widget.raw_text=options[0] if options else ''"
)
s = s.replace("cat=self.form['category'].text", "cat=self.form['category'].raw_text")
s = s.replace(
    "v={k:w.text.strip() for k,w in self.form.items()}",
    "v={k:(w.raw_text if isinstance(w,FSpinner) else w.text.strip()) for k,w in self.form.items()}"
)

p.write_text(s, encoding="utf-8")
spec = Path("app/buildozer.spec")
b = spec.read_text(encoding="utf-8")
if "version = 0.8.0" not in b:
    raise SystemExit("Unexpected buildozer.spec version")
spec.write_text(b.replace("version = 0.8.0", "version = 0.8.1", 1), encoding="utf-8")
print("Applied Persian font, RTL and dropdown fixes; app version 0.8.1")
