#!/usr/bin/env bash
# Adds «رقيب» to the applications menu (Pop!_OS / GNOME / any freedesktop menu).
#   ./install-desktop.sh                 add the menu entry (engine, provider, model, keys: the app's Settings screen)
#   ./install-desktop.sh --uninstall
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/raqeeb"
ENTRY="$APPS/raqeeb.desktop"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$ENTRY"; update-desktop-database "$APPS" 2>/dev/null || true
  echo "أُزيل رقيب من قائمة التطبيقات. الإعدادات باقية في $CONF"; exit 0
fi

PY="$ROOT/.venv/bin/python"
[[ -x "$PY" ]] || { echo "لا توجد بيئة .venv في $ROOT — أنشئها وثبّت المتطلبات أولًا (README)." >&2; exit 1; }

if ! "$PY" -c "import PySide6.QtWebEngineWidgets" 2>/dev/null; then
  echo "تنبيه: نافذة رقيب المستقلة تحتاج: pip install -r requirements-app.txt  و  sudo apt install libxcb-cursor0" >&2
  echo "        بدونها سيُفتح رقيب في نافذة Chromium بملف تعريف منفصل." >&2
fi
mkdir -p "$APPS" "$CONF"; chmod 700 "$CONF"
umask 077
if [[ "${1:-}" == "--browser-use" ]]; then
  echo "تنبيه: المزوّد والنموذج والمفتاح أصبحت من شاشة «الإعدادات» داخل رقيب؛ لم يعد السكربت يطلبها." >&2
fi
[[ -f "$CONF/env" ]] || printf '# Raqeeb launcher (port/paths only). Engine, provider, model and keys: the Settings screen.\n' > "$CONF/env"
chmod 600 "$CONF/env"

cat > "$ENTRY" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Raqeeb
Name[ar]=رقيب
GenericName=Acceptance Audit Lab
GenericName[ar]=مختبر تدقيق القبول
Comment=Dual-engine functional acceptance audit with signed evidence
Comment[ar]=تدقيق قبول وظيفي بفاحص ومراجع مستقلين وأدلة موقّعة
Exec="$PY" "$ROOT/desktop.py"
Path=$ROOT
Icon=$ROOT/raq/icon.svg
Terminal=false
Categories=Development;Utility;
Keywords=audit;QA;testing;raqeeb;رقيب;تدقيق;
StartupWMClass=Raqeeb
EOF
chmod 644 "$ENTRY"
command -v desktop-file-validate >/dev/null && desktop-file-validate "$ENTRY" || true
update-desktop-database "$APPS" 2>/dev/null || true
echo "تمت إضافة «رقيب» إلى قائمة التطبيقات. افتحه واضبط المزوّد والنموذج والمفتاح من «⚙ الإعدادات»."
