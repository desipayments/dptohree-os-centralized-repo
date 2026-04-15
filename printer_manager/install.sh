#!/bin/bash

# Universal Installer for Printer Manager
# This script will convert printer_manager.py into a service with desktop launcher

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PYTHON_FILE="printer_manager.py"
SERVICE_NAME="printer-manager"
DISPLAY_NAME="Printer Manager"
DESKTOP_ICON="printer"
APP_NAME="Printer Auto Setup"

# Helper functions for status output


echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Printer Manager Service Installer${NC}"
echo -e "${GREEN}========================================${NC}"

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}This script must be run as root (use sudo)${NC}" 
   exit 1
fi

# Check if Python file exists
if [ ! -f "$PYTHON_FILE" ]; then
    echo -e "${RED}Error: $PYTHON_FILE not found in current directory!${NC}"
    echo -e "${YELLOW}Please make sure $PYTHON_FILE is in the same directory as this installer${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Found $PYTHON_FILE${NC}"

# Check for required dependencies
echo -e "${YELLOW}Checking dependencies...${NC}"
MISSING_DEPS=()

if ! command -v python3 &> /dev/null; then
    MISSING_DEPS+=("python3")
fi

if ! command -v lpadmin &> /dev/null; then
    MISSING_DEPS+=("cups")
fi

if ! python3 -c "import gi" 2>/dev/null; then
    MISSING_DEPS+=("python3-gi python3-gi-cairo gir1.2-gtk-3.0")
fi

if ! command -v xauth &> /dev/null; then
    MISSING_DEPS+=("xauth")
fi

if ! command -v wmctrl &> /dev/null; then
    MISSING_DEPS+=("wmctrl")
fi

if [ ${#MISSING_DEPS[@]} -gt 0 ]; then
    echo -e "${YELLOW}Installing missing dependencies: ${MISSING_DEPS[*]}${NC}"
    apt-get update
    apt-get install -y "${MISSING_DEPS[@]}"
    echo -e "${GREEN}✓ Dependencies installed${NC}"
else
    echo -e "${GREEN}✓ All dependencies satisfied${NC}"
fi


# Create directories
echo -e "${YELLOW}Creating directories...${NC}"
mkdir -p /opt/printer-manager
mkdir -p /var/log/printer-manager
mkdir -p /usr/local/bin
mkdir -p /usr/share/icons/hicolor/128x128/apps
mkdir -p /etc/printer-manager
mkdir -p /etc/systemd/system

# Copy Python file to installation directory
echo -e "${YELLOW}Installing Python script...${NC}"
cp "$PYTHON_FILE" /opt/printer-manager/
chmod +x /opt/printer-manager/"$PYTHON_FILE"

# Make sure the Python file has shebang line
if ! head -n 1 /opt/printer-manager/"$PYTHON_FILE" | grep -q "^#!/usr/bin/env python3"; then
    echo -e "${YELLOW}Adding shebang line to Python file...${NC}"
    sed -i '1i#!/usr/bin/env python3\n' /opt/printer-manager/"$PYTHON_FILE"
fi

# Create service wrapper that runs as daemon (without --app)
echo -e "${YELLOW}Creating service wrapper...${NC}"
cat > /usr/local/bin/printer-manager-service <<'EOF'
#!/bin/bash
# Wrapper script to run printer manager as service (background mode)

cd /opt/printer-manager

# Run the Python script as service (no --app argument)
exec python3 /opt/printer-manager/printer_manager.py
EOF

chmod +x /usr/local/bin/printer-manager-service

# Add xhost access for root at startup
cat > /etc/profile.d/printer-manager-xhost.sh <<'EOF'
#!/bin/bash
# Allow root to access X display for Printer Manager
if [ -n "$DISPLAY" ] && [ "$USER" != "root" ]; then
    xhost +SI:localuser:root 2>/dev/null || true
fi
EOF
chmod +x /etc/profile.d/printer-manager-xhost.sh

# Also add to lightdm or display manager startup
if [ -d /etc/lightdm/lightdm.conf.d ]; then
    cat > /etc/lightdm/lightdm.conf.d/99-printer-manager.conf <<'EOF'
[Seat:*]
display-setup-script=xhost +SI:localuser:root
EOF
fi

# For GDM
if [ -d /etc/gdm3/Init ]; then
    cat > /etc/gdm3/Init/Default <<'EOF'
#!/bin/bash
xhost +SI:localuser:root
EOF
fi

# Create desktop launcher - DIRECT VERSION (no wrapper script)
echo -e "${YELLOW}Creating desktop launcher...${NC}"
cat > /usr/local/bin/printer-manager-gui <<'EOF'
#!/bin/bash
# Direct launcher for Printer Manager GUI

# Get the real user (not root)
if [ -n "$SUDO_USER" ]; then
    REAL_USER="$SUDO_USER"
else
    REAL_USER=$(whoami)
fi

# Get the user's home directory
USER_HOME=$(getent passwd $REAL_USER | cut -d: -f6)

# Get the user's display
DISPLAY=""
if [ -z "$DISPLAY" ]; then
    # Try to find the display
    for display_num in :0 :1 :2 :3; do
        if [ -f "/tmp/.X11-unix/X${display_num:1}" ]; then
            DISPLAY="$display_num"
            break
        fi
    done
fi

# Set default display if not found
DISPLAY="${DISPLAY:-:0}"

# Set Xauthority path
XAUTHORITY_PATH=""
for xauth_path in "$USER_HOME/.Xauthority" "/run/user/$(id -u $REAL_USER)/gdm/Xauthority" "/run/user/$(id -u $REAL_USER)/xauth/Xauthority"; do
    if [ -f "$xauth_path" ]; then
        XAUTHORITY_PATH="$xauth_path"
        break
    fi
done

# Add root to X server access
xhost +SI:localuser:root 2>/dev/null || true

# Launch the GUI directly
if [ "$REAL_USER" != "root" ]; then
    sudo -u "$REAL_USER" env DISPLAY="$DISPLAY" XAUTHORITY="$XAUTHORITY_PATH" \
         GDK_BACKEND=x11 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
         python3 /opt/printer-manager/printer_manager.py --app
else
    python3 /opt/printer-manager/printer_manager.py --app
fi
EOF

chmod +x /usr/local/bin/printer-manager-gui

# Create systemd service file
echo -e "${YELLOW}Creating systemd service...${NC}"
cat > /etc/systemd/system/$SERVICE_NAME.service <<'EOF'
[Unit]
Description=Printer Manager Service
After=network.target cups.service
Wants=cups.service

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=/opt/printer-manager
ExecStart=/usr/local/bin/printer-manager-service
Restart=always
RestartSec=5
StandardOutput=append:/var/log/printer-manager/output.log
StandardError=append:/var/log/printer-manager/error.log
SyslogIdentifier=printer-manager

# Security hardening
NoNewPrivileges=no
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF

# Create log files
touch /var/log/printer-manager/output.log
touch /var/log/printer-manager/error.log
chmod 644 /var/log/printer-manager/*.log

# Create a printer icon
echo -e "${YELLOW}Setting up printer icon...${NC}"

cat > /usr/share/icons/hicolor/128x128/apps/printer-manager.svg <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M6 9V2h12v7"/>
  <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/>
  <path d="M6 14h12v8H6z"/>
  <path d="M18 9h.01"/>
</svg>
EOF

# Convert SVG to PNG if convert is available
if command -v convert &> /dev/null; then
    convert /usr/share/icons/hicolor/128x128/apps/printer-manager.svg \
            /usr/share/icons/hicolor/128x128/apps/printer-manager.png 2>/dev/null || true
fi

# Create desktop launcher entry
echo -e "${YELLOW}Creating desktop launcher entry...${NC}"
cat > /usr/share/applications/$SERVICE_NAME.desktop <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$DISPLAY_NAME
Comment=Manage printers and print jobs automatically
Exec=/usr/local/bin/printer-manager-gui
Icon=printer-manager
Terminal=false
Categories=System;Printing;Utility;
StartupNotify=true
Keywords=printer;print;manage;queue;usb;auto-setup
X-GNOME-UsesNotifications=true
EOF

# Create desktop shortcut for the user
if [ -n "$SUDO_USER" ]; then
    USER_HOME=$(getent passwd $SUDO_USER | cut -d: -f6)
    if [ -d "$USER_HOME/Desktop" ]; then
        echo -e "${YELLOW}Creating desktop shortcut...${NC}"
        
        cat > "$USER_HOME/Desktop/printer-manager.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$DISPLAY_NAME
Comment=Manage printers and print jobs
Exec=/usr/local/bin/printer-manager-gui
Icon=printer-manager
Terminal=false
Categories=System;Printing;Utility;
StartupNotify=true
EOF
        chmod +x "$USER_HOME/Desktop/printer-manager.desktop"
        chown $SUDO_USER:$SUDO_USER "$USER_HOME/Desktop/printer-manager.desktop"
    fi
fi

# Create service control commands
echo -e "${YELLOW}Creating service control commands...${NC}"
cat > /usr/local/bin/printer-manager-service-ctl <<'EOF'
#!/bin/bash
# Control the printer manager service
case "$1" in
    start)
        sudo systemctl start printer-manager
        ;;
    stop)
        sudo systemctl stop printer-manager
        ;;
    restart)
        sudo systemctl restart printer-manager
        ;;
    status)
        sudo systemctl status printer-manager
        ;;
    logs)
        sudo journalctl -u printer-manager -f
        ;;
    *)
        echo "Usage: printer-manager-service-ctl {start|stop|restart|status|logs}"
        ;;
esac
EOF

cat > /usr/local/bin/printer-manager-logs <<'EOF'
#!/bin/bash
# View Printer Manager logs
echo "=== Printer Manager Output Log ==="
tail -f /var/log/printer-manager/output.log
EOF

cat > /usr/local/bin/printer-manager-status <<'EOF'
#!/bin/bash
# Printer Manager Status
echo "=== Printer Manager Status ==="
echo ""
if systemctl is-active --quiet printer-manager; then
    echo -e "✅ Service: \033[32mRunning\033[0m"
else
    echo -e "❌ Service: \033[31mStopped\033[0m"
fi
echo ""
echo "Recent output:"
tail -20 /var/log/printer-manager/output.log 2>/dev/null || echo "No logs yet"
EOF

chmod +x /usr/local/bin/printer-manager-service-ctl
chmod +x /usr/local/bin/printer-manager-logs
chmod +x /usr/local/bin/printer-manager-status

# Update icon cache
echo -e "${YELLOW}Updating icon cache...${NC}"
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true

# Reload systemd and enable service
echo -e "${YELLOW}Starting service...${NC}"
systemctl daemon-reload
systemctl enable $SERVICE_NAME.service
systemctl restart $SERVICE_NAME.service

# Update desktop database
update-desktop-database /usr/share/applications/ 2>/dev/null || true

# Wait for service to start
sleep 2

# Check if service is running
echo -e "${YELLOW}Checking service status...${NC}"
if systemctl is-active --quiet $SERVICE_NAME; then
    echo -e "${GREEN}✓ Service is running successfully!${NC}"
else
    echo -e "${RED}✗ Service failed to start. Checking logs...${NC}"
    journalctl -u $SERVICE_NAME -n 20 --no-pager
    echo -e "${YELLOW}You can check logs manually: sudo journalctl -u $SERVICE_NAME -f${NC}"
fi

# Create uninstall script
echo -e "${YELLOW}Creating uninstall script...${NC}"
cat > /usr/local/bin/printer-manager-uninstall <<'EOF'
#!/bin/bash
# Uninstall Printer Manager

if [[ $EUID -ne 0 ]]; then
   echo "This script must be run as root (use sudo)"
   exit 1
fi

echo "Stopping service..."
systemctl stop printer-manager
systemctl disable printer-manager

echo "Removing files..."
rm -f /etc/systemd/system/printer-manager.service
rm -rf /opt/printer-manager
rm -rf /var/log/printer-manager
rm -f /usr/local/bin/printer-manager-service
rm -f /usr/local/bin/printer-manager-gui
rm -f /usr/local/bin/printer-manager-service-ctl
rm -f /usr/local/bin/printer-manager-logs
rm -f /usr/local/bin/printer-manager-status
rm -f /usr/local/bin/printer-manager-uninstall
rm -f /usr/share/applications/printer-manager.desktop
rm -f /usr/share/icons/hicolor/128x128/apps/printer-manager.svg
rm -f /usr/share/icons/hicolor/128x128/apps/printer-manager.png
rm -f /etc/profile.d/printer-manager-xhost.sh

# Remove desktop shortcut if exists
if [ -n "$SUDO_USER" ]; then
    USER_HOME=$(getent passwd $SUDO_USER | cut -d: -f6)
    rm -f "$USER_HOME/Desktop/printer-manager.desktop"
fi

systemctl daemon-reload
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true

echo "Printer Manager uninstalled successfully!"
EOF

chmod +x /usr/local/bin/printer-manager-uninstall

# Create configuration file
cat > /etc/printer-manager/config.conf <<EOF
# Printer Manager Configuration
# Generated by installer on $(date)

# Service settings
SERVICE_NAME=$SERVICE_NAME
SCAN_INTERVAL=3

# Auto-start on boot
AUTO_START=true

# Log settings
LOG_LEVEL=INFO
LOG_FILE=/var/log/printer-manager/output.log
ERROR_LOG=/var/log/printer-manager/error.log
EOF

# Copy logo if it exists
if [ -f logo.png ]; then
    cp logo.png /opt/printer-manager/logo.png
fi

./disable_printer.sh

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Installation Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e ""
echo -e "${BLUE}✓ Your Printer Manager has been installed with:${NC}"
echo -e "  ${GREEN}•${NC} Background service (auto-starts on boot)"
echo -e "  ${GREEN}•${NC} Desktop launcher with printer icon"
echo -e "  ${GREEN}•${NC} Desktop shortcut (if desktop exists)"
echo -e "  ${GREEN}•${NC} Command line tools"
echo -e "  ${GREEN}•${NC} Ubuntu default printer services disabled"
echo -e ""
echo -e "${BLUE}Ways to launch your Printer Manager:${NC}"
echo -e "  ${GREEN}•${NC} Applications Menu → ${YELLOW}Printer Manager${NC}"
echo -e "  ${GREEN}•${NC} Desktop shortcut: ${YELLOW}Double-click on desktop icon${NC}"
echo -e "  ${GREEN}•${NC} Command line: ${YELLOW}printer-manager-gui${NC}"
echo -e "  ${GREEN}•${NC} Direct: ${YELLOW}python3 /opt/printer-manager/printer_manager.py --app${NC}"
echo -e ""
echo -e "${BLUE}Service Management:${NC}"
echo -e "  ${GREEN}•${NC} Status: ${YELLOW}printer-manager-status${NC}"
echo -e "  ${GREEN}•${NC} Logs: ${YELLOW}printer-manager-logs${NC}"
echo -e "  ${GREEN}•${NC} Control: ${YELLOW}printer-manager-service-ctl {start|stop|restart|status|logs}${NC}"
echo -e "  ${GREEN}•${NC} Uninstall: ${YELLOW}sudo printer-manager-uninstall${NC}"
echo -e ""
echo -e "${BLUE}Log files:${NC}"
echo -e "  ${GREEN}•${NC} /var/log/printer-manager/output.log"
echo -e "  ${GREEN}•${NC} /var/log/printer-manager/error.log"
echo -e "  ${GREEN}•${NC} /var/log/printer-manager/install.log"
echo -e ""
echo -e "${GREEN}========================================${NC}"
echo -e "${YELLOW}Note: The service runs in background monitoring for USB printers${NC}"
echo -e "${YELLOW}The desktop launcher runs with --app argument to open the GUI${NC}"
echo -e "${GREEN}========================================${NC}"

# Ask if user wants to launch now
if [ -n "$SUDO_USER" ]; then
    echo -e ""
    read -p "Do you want to launch Printer Manager now? (y/n): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        # Launch as the real user
        sudo -u $SUDO_USER /usr/local/bin/printer-manager-gui &
        echo -e "${GREEN}Printer Manager launched!${NC}"
    fi
fi
