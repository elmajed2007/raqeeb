#!/usr/bin/env bash
# Adds «رقيب» to the applications menu (Pop!_OS / GNOME / any freedesktop menu).
#   ./install-desktop.sh                 Playwright examiner (no API key)
#   ./install-desktop.sh --browser-use   model-driven examiner; asks for the API key without echoing it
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
  "$PY" -c "import browser_use" 2>/dev/null || { echo "browser-use غير مثبت: pip install -r requirements-bu.txt" >&2; exit 1; }
  read -r -p "النموذج [anthropic:claude-sonnet-5-5]: " MODEL; MODEL="${MODEL:-anthropic:claude-sonnet-5-5}"
  case "$MODEL" in anthropic:*) KEYVAR=ANTHROPIC_API_KEY ;; openai:*) KEYVAR=OPENAI_API_KEY ;;
    *) echo "النموذج يجب أن يبدأ بـ anthropic: أو openai:" >&2; exit 1 ;; esac
  read -r -s -p "$KEYVAR (لن يظهر): " KEY; echo
  [[ -n "$KEY" ]] || { echo "لم يُدخل مفتاح." >&2; exit 1; }
  printf 'RAQEEB_ENGINE=browser-use\nRAQEEB_BU_LLM=%s\n%s=%s\nRAQEEB_HEADED=0\n' "$MODEL" "$KEYVAR" "$KEY" > "$CONF/env"
elif [[ ! -f "$CONF/env" ]]; then
  printf 'RAQEEB_ENGINE=playwright\nRAQEEB_HEADED=0\n' > "$CONF/env"
fi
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
echo "تمت إضافة «رقيب» إلى قائمة التطبيقات. الإعدادات: $CONF/env (صلاحية 600)."
