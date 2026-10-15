#!/usr/bin/env bash
# =============================================================================
# FortiVPN Auto-Connect - macOS Kurulum Sihirbazı
# Çift tıkla çalıştır, gerisini halleder.
# =============================================================================
set -euo pipefail

# ── Renkler ──────────────────────────────────────────────────────────────────
BOLD="\033[1m"; RESET="\033[0m"
GREEN="\033[1;32m"; YELLOW="\033[1;33m"; RED="\033[1;31m"; CYAN="\033[1;36m"; BLUE="\033[1;34m"

hdr()  { echo -e "\n${BLUE}${BOLD}=== $* ===${RESET}"; }
info() { echo -e "${CYAN}[INFO]${RESET} $*"; }
ok()   { echo -e "${GREEN}[OK]${RESET}   $*"; }
warn() { echo -e "${YELLOW}[UYARI]${RESET} $*"; }
err()  { echo -e "${RED}[HATA]${RESET} $*"; }

clear
echo -e "${BLUE}${BOLD}"
echo "  ╔══════════════════════════════════════════════════╗"
echo "  ║        FortiVPN Auto-Connect  v2.0               ║"
echo "  ║        macOS Kurulum Sihirbazı                   ║"
echo "  ╚══════════════════════════════════════════════════╝"
echo -e "${RESET}"

# ── Script kendi dizininden çalışmalı ────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

info "Kurulum dizini: $PROJECT_DIR"

# ── Mimari tespiti ────────────────────────────────────────────────────────────
ARCH="$(uname -m)"
if [ "$ARCH" = "arm64" ]; then
    BREW_PREFIX="/opt/homebrew"
else
    BREW_PREFIX="/usr/local"
fi

# ── 1. Homebrew ───────────────────────────────────────────────────────────────
hdr "1/5  Homebrew"

if ! command -v brew &>/dev/null; then
    if [ -x "$BREW_PREFIX/bin/brew" ]; then
        eval "$($BREW_PREFIX/bin/brew shellenv)"
    fi
fi

if command -v brew &>/dev/null; then
    ok "Homebrew mevcut: $(brew --version | head -1)"
else
    warn "Homebrew bulunamadı. Otomatik kuruluyor (internet bağlantısı gerekli)..."
    echo -e "${YELLOW}macOS geliştirici araçları da yüklenebilir; şifreniz istenirse girin.${RESET}"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

    # PATH'e ekle
    if [ -x "/opt/homebrew/bin/brew" ]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
        BREW_PREFIX="/opt/homebrew"
    elif [ -x "/usr/local/bin/brew" ]; then
        eval "$(/usr/local/bin/brew shellenv)"
        BREW_PREFIX="/usr/local"
    fi

    if ! command -v brew &>/dev/null; then
        err "Homebrew kurululamadı. Lütfen manuel kurun: https://brew.sh"
        read -p "Devam etmek için Enter'a basın..." _
        exit 1
    fi
    ok "Homebrew kuruldu."
fi

# ── 2. Python 3 ───────────────────────────────────────────────────────────────
hdr "2/5  Python 3"

PYTHON_BIN=""
for py in python3 "$BREW_PREFIX/bin/python3" /usr/bin/python3; do
    if command -v "$py" &>/dev/null && "$py" -c "import sys; sys.exit(0 if sys.version_info>=(3,8) else 1)" 2>/dev/null; then
        PYTHON_BIN="$py"
        break
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    info "Python 3.8+ bulunamadı, Homebrew ile kuruluyor..."
    brew install python
    PYTHON_BIN="$BREW_PREFIX/bin/python3"
fi

PY_VER="$("$PYTHON_BIN" --version 2>&1)"
ok "$PY_VER — $PYTHON_BIN"

# ── 3. openfortivpn ───────────────────────────────────────────────────────────
hdr "3/5  openfortivpn (FortiGate VPN motoru)"

OFV_BIN="$(command -v openfortivpn 2>/dev/null || echo "")"
if [ -z "$OFV_BIN" ]; then
    OFV_BIN="$BREW_PREFIX/bin/openfortivpn"
fi

if [ -x "$OFV_BIN" ]; then
    ok "openfortivpn mevcut: $("$OFV_BIN" --version 2>&1 | head -1)"
else
    info "openfortivpn kuruluyor (Homebrew)..."
    brew install openfortivpn
    OFV_BIN="$BREW_PREFIX/bin/openfortivpn"
    ok "openfortivpn kuruldu: $("$OFV_BIN" --version 2>&1 | head -1)"
fi

# -- openconnect (isteğe bağlı - FortiGate + Cisco AnyConnect + Pulse + GP + F5) --
hdr "3.5/5  openconnect (opsiyonel - çoklu VPN protokolü desteği)"
echo ""
echo "  openconnect; FortiGate'e ek olarak Cisco AnyConnect, Pulse/Ivanti,"
echo "  GlobalProtect, F5 BigIP gibi VPN protokollerini de destekler."
echo ""
read -p "  openconnect kurulsun mu? (e/H — varsayılan: Hayır): " INSTALL_OC
echo ""

OC_BIN="$(command -v openconnect 2>/dev/null || echo "")"
if [ -z "$OC_BIN" ]; then
    OC_BIN="$BREW_PREFIX/bin/openconnect"
fi

if [[ "$INSTALL_OC" =~ ^[eEyY]$ ]]; then
    if [ -x "$OC_BIN" ]; then
        ok "openconnect zaten mevcut: $("$OC_BIN" --version 2>&1 | head -1)"
    else
        info "openconnect kuruluyor (Homebrew)..."
        brew install openconnect
        OC_BIN="$BREW_PREFIX/bin/openconnect"
        ok "openconnect kuruldu: $("$OC_BIN" --version 2>&1 | head -1)"
    fi
    warn "openconnect kullanmak için .env dosyasında: VPN_BACKEND=openconnect"
    warn "Protokol seçimi için:                       VPN_PROTOCOL=fortinet (veya anyconnect, pulse, gp, f5)"
else
    if [ -x "$OC_BIN" ]; then
        ok "openconnect zaten mevcut (atlandı)."
    else
        info "openconnect kurulmadı. İleride istersen: brew install openconnect"
    fi
fi

# ── 4. Python sanal ortam ve bağımlılıklar ────────────────────────────────────
hdr "4/5  Python bağımlılıkları"

VENV_DIR="$PROJECT_DIR/.venv"
if [ ! -f "$VENV_DIR/bin/python3" ]; then
    info "İzole sanal ortam oluşturuluyor (.venv)..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

info "Kütüphaneler güncelleniyor..."
"$VENV_DIR/bin/pip" install --upgrade pip --quiet
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/requirements.txt" --quiet
ok "Bağımlılıklar kuruldu."

# ── .env yapılandırma ────────────────────────────────────────────────────────
if [ ! -f "$PROJECT_DIR/.env" ]; then
    if [ -f "$PROJECT_DIR/.env.example" ]; then
        cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
        info ".env şablonu oluşturuldu. VPN ve IMAP bilgilerinizi girin."
    fi
else
    ok "Mevcut .env yapılandırması korundu."
fi

# ── 5. Masaüstü başlatıcıları ─────────────────────────────────────────────────
hdr "5/5  Masaüstü başlatıcıları"

DESKTOP="$HOME/Desktop"

# --- FortiVPN_Baslat.command ---
LAUNCHER_CMD="$PROJECT_DIR/FortiVPN_Baslat.command"
cat > "$LAUNCHER_CMD" << LAUNCHER_EOF
#!/usr/bin/env bash
cd "$PROJECT_DIR" || exit 1
export PATH="$BREW_PREFIX/bin:/usr/local/bin:\$PATH"
if [ -f ".venv/bin/python3" ]; then
    exec ".venv/bin/python3" main.py
else
    exec python3 main.py
fi
LAUNCHER_EOF
chmod +x "$LAUNCHER_CMD"

# Masaüstüne kopyala
if [ -d "$DESKTOP" ] && [ "$(realpath "$PROJECT_DIR")" != "$(realpath "$DESKTOP/FortiVPN" 2>/dev/null || echo "")" ]; then
    cp "$LAUNCHER_CMD" "$DESKTOP/FortiVPN_Baslat.command"
    chmod +x "$DESKTOP/FortiVPN_Baslat.command"
fi

# --- FortiVPN.app ---
APP_DIR="$PROJECT_DIR/FortiVPN.app"
mkdir -p "$APP_DIR/Contents/MacOS"

cat > "$APP_DIR/Contents/Info.plist" << PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>FortiVPN</string>
    <key>CFBundleIdentifier</key>
    <string>com.kolaysoft.fortivpn</string>
    <key>CFBundleName</key>
    <string>FortiVPN</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.0.0</string>
    <key>LSMinimumSystemVersion</key>
    <string>10.13</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
PLIST_EOF

cat > "$APP_DIR/Contents/MacOS/FortiVPN" << APP_EOF
#!/usr/bin/env bash
DIR="$PROJECT_DIR"
cd "\$DIR" || exit 1
export PATH="$BREW_PREFIX/bin:/usr/local/bin:\$PATH"
if [ -f "\$DIR/.venv/bin/python3" ]; then
    exec "\$DIR/.venv/bin/python3" main.py
else
    exec python3 main.py
fi
APP_EOF
chmod +x "$APP_DIR/Contents/MacOS/FortiVPN"

# Masaüstüne .app kopyala
if [ -d "$DESKTOP" ] && [ "$(realpath "$APP_DIR")" != "$(realpath "$DESKTOP/FortiVPN.app" 2>/dev/null || echo "")" ]; then
    rm -rf "$DESKTOP/FortiVPN.app" 2>/dev/null || true
    cp -R "$APP_DIR" "$DESKTOP/FortiVPN.app"
fi

ok "Masaüstüne başlatıcılar eklendi."

# ── Tamamlandı ─────────────────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}${BOLD}╔══════════════════════════════════════════════════╗"
echo "  Kurulum tamamlandı!                               "
echo -e "╚══════════════════════════════════════════════════╝${RESET}"
echo ""
echo "  Sonraki adımlar:"
echo -e "  1) ${BOLD}.env${RESET} dosyasını VPN ve IMAP bilgilerinizle doldurun"
echo -e "     Dosya: ${CYAN}$PROJECT_DIR/.env${RESET}"
echo ""
echo -e "  2) Masaüstündeki ${BOLD}FortiVPN.app${RESET} veya"
echo -e "     ${BOLD}FortiVPN_Baslat.command${RESET} dosyasına çift tıklayın."
echo ""

# İlk açılışta Gatekeeper uyarısını geçmek için .app'i kaydet
if command -v xattr &>/dev/null; then
    xattr -dr com.apple.quarantine "$APP_DIR" 2>/dev/null || true
    xattr -dr com.apple.quarantine "$LAUNCHER_CMD" 2>/dev/null || true
    [ -f "$DESKTOP/FortiVPN.app" ] && xattr -dr com.apple.quarantine "$DESKTOP/FortiVPN.app" 2>/dev/null || true
    [ -f "$DESKTOP/FortiVPN_Baslat.command" ] && xattr -dr com.apple.quarantine "$DESKTOP/FortiVPN_Baslat.command" 2>/dev/null || true
fi

read -p "Uygulamayı şimdi başlatmak ister misiniz? (E/h): " LAUNCH_NOW
if [[ "$LAUNCH_NOW" =~ ^[eEyY]$ ]] || [ -z "$LAUNCH_NOW" ]; then
    info "FortiVPN başlatılıyor..."
    nohup "$VENV_DIR/bin/python3" "$PROJECT_DIR/main.py" > /dev/null 2>&1 &
fi
