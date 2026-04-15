#!/bin/bash

# Uninstall Script for Printer Manager
# This will completely remove all installed components

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

SERVICE_NAME="printer-manager"
DISPLAY_NAME="Printer Manager"

echo -e "${RED}========================================${NC}"
echo -e "${RED}Printer Manager Uninstaller${NC}"
echo -e "${RED}========================================${NC}"

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}This script must be run as root (use sudo)${NC}" 
   exit 1
fi

echo -e "${YELLOW}This will completely remove Printer Manager and all its components${NC}"
echo -e "${RED}Warning: This action cannot be undone!${NC}"
read -p "Are you sure you want to continue? (y/n): " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo -e "${GREEN}Uninstall cancelled.${NC}"
    exit 0
fi

# Stop the service if running
echo -e "${YELLOW}Stopping service...${NC}"
if systemctl is-active --quiet $SERVICE_NAME 2>/dev/null; then
    systemctl stop $SERVICE_NAME
    echo -e "${GREEN}✓ Service stopped${NC}"
else
    echo -e "${YELLOW}Service not running${NC}"
fi

# Disable service from starting on boot
echo -e "${YELLOW}Disabling service...${NC}"
if systemctl is-enabled --quiet $SERVICE_NAME 2>/dev/null; then
    systemctl disable $SERVICE_NAME
    echo -e "${GREEN}✓ Service disabled${NC}"
else
    echo -e "${YELLOW}Service not enabled${NC}"
fi

# Remove systemd service file
echo -e "${YELLOW}Removing systemd service...${NC}"
rm -f /etc/systemd/system/$SERVICE_NAME.service
systemctl daemon-reload
echo -e "${GREEN}✓ Systemd service removed${NC}"

# Remove application directory
echo -e "${YELLOW}Removing application files...${NC}"
rm -rf /opt/printer-manager
echo -e "${GREEN}✓ Application directory removed${NC}"

# Remove log files
echo -e "${YELLOW}Removing log files...${NC}"
rm -rf /var/log/printer-manager
echo -e "${GREEN}✓ Log files removed${NC}"

# Remove configuration directory
echo -e "${YELLOW}Removing configuration...${NC}"
rm -rf /etc/printer-manager
echo -e "${GREEN}✓ Configuration removed${NC}"

# Remove binary executables
echo -e "${YELLOW}Removing executables...${NC}"
rm -f /usr/local/bin/printer-manager-service
rm -f /usr/local/bin/printer-manager-desktop
rm -f /usr/local/bin/printer-manager-custom
rm -f /usr/local/bin/printer-manager-gui
rm -f /usr/local/bin/printer-manager-service-ctl
rm -f /usr/local/bin/printer-manager-logs
rm -f /usr/local/bin/printer-manager-status
rm -f /usr/local/bin/printer-manager-uninstall
echo -e "${GREEN}✓ Executables removed${NC}"

# Remove desktop launchers
echo -e "${YELLOW}Removing desktop launchers...${NC}"
rm -f /usr/share/applications/$SERVICE_NAME.desktop
rm -f /usr/share/applications/${SERVICE_NAME}-custom.desktop
update-desktop-database /usr/share/applications/ 2>/dev/null || true
echo -e "${GREEN}✓ Desktop launchers removed${NC}"

# Remove icons
echo -e "${YELLOW}Removing icons...${NC}"
rm -f /usr/share/icons/hicolor/128x128/apps/printer-manager.svg
rm -f /usr/share/icons/hicolor/128x128/apps/printer-manager.png
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true
echo -e "${GREEN}✓ Icons removed${NC}"

# Remove desktop shortcut for the user who installed
if [ -n "$SUDO_USER" ]; then
    USER_HOME=$(getent passwd $SUDO_USER | cut -d: -f6)
    echo -e "${YELLOW}Removing desktop shortcut for $SUDO_USER...${NC}"
    rm -f "$USER_HOME/Desktop/printer-manager.desktop"
    echo -e "${GREEN}✓ Desktop shortcut removed${NC}"
fi

# Remove any lingering lock files
echo -e "${YELLOW}Cleaning up lock files...${NC}"
rm -f /tmp/printer_autosetup/app.lock 2>/dev/null || true
rmdir /tmp/printer_autosetup 2>/dev/null || true
echo -e "${GREEN}✓ Lock files removed${NC}"

# Optional: Remove dependencies (commented out by default)
echo -e "${YELLOW}Note: The following packages were installed as dependencies:${NC}"
echo -e "  - python3-gi"
echo -e "  - python3-gi-cairo"
echo -e "  - gir1.2-gtk-3.0"
echo -e "  - zenity"
echo -e "  - cups"
echo -e ""
read -p "Do you want to remove these dependencies? (y/n): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo -e "${YELLOW}Removing dependencies...${NC}"
    apt-get remove -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 zenity cups 2>/dev/null || true
    apt-get autoremove -y
    echo -e "${GREEN}✓ Dependencies removed${NC}"
else
    echo -e "${YELLOW}Keeping dependencies (you can remove manually if needed)${NC}"
fi

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Uninstall Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}✓ Printer Manager has been completely removed${NC}"
echo -e ""
echo -e "${YELLOW}Note: Your original printer_manager.py file was not deleted.${NC}"
echo -e "${YELLOW}You can find it in the directory where you ran the installer.${NC}"
echo -e "${GREEN}========================================${NC}"