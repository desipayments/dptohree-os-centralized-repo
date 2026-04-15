#!/bin/bash

# Cash Drawer Controller Installer - Permanent Permissions
# No logout required!

set -e

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Cash Drawer Controller Installer${NC}"
echo -e "${GREEN}========================================${NC}"

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
    echo -e "${RED}Please run with sudo: sudo bash installer.sh${NC}"
    exit 1
fi

# Fix dpkg if needed
if [ -f /var/lib/dpkg/updates/0000 ]; then
    echo -e "${YELLOW}Fixing dpkg interruption...${NC}"
    dpkg --configure -a
    apt-get install -f -y
fi

# Configuration
APP_NAME="cash-drawer"
APP_DIR="/opt/$APP_NAME"
SERVICE_FILE="/etc/systemd/system/$APP_NAME.service"
PYTHON_SCRIPT="app.py"

# Create application directory
echo -e "${GREEN}Creating application directory...${NC}"
mkdir -p $APP_DIR

# Copy your Python script
if [ -f "$PYTHON_SCRIPT" ]; then
    cp $PYTHON_SCRIPT $APP_DIR/app.py
    chmod +x $APP_DIR/app.py
    echo -e "${GREEN}✓ Script copied${NC}"
else
    echo -e "${RED}Error: $PYTHON_SCRIPT not found in current directory${NC}"
    exit 1
fi

# Install dependencies
echo -e "${GREEN}Installing dependencies...${NC}"
apt-get update -y
apt-get install -y python3-pip python3-gi python3-gi-cairo gir1.2-gtk-3.0
pip3 install pyserial --break-system-packages 2>/dev/null || pip3 install pyserial

# Add user to dialout group
echo -e "${GREEN}Adding user to dialout group...${NC}"
usermod -a -G dialout $SUDO_USER

# Apply group change to current session without logout
echo -e "${GREEN}Applying group changes to current session...${NC}"
sg dialout -c "echo 'Group dialout applied'"

# Create udev rule for permanent permission (works immediately)
echo -e "${GREEN}Creating udev rule for permanent serial permissions...${NC}"
cat > /etc/udev/rules.d/99-usb-serial.rules << 'EOF'
# USB Serial devices - give full read/write permissions
SUBSYSTEM=="tty", ATTRS{idVendor}=="*", ATTRS{idProduct}=="*", MODE="0666"

# Specific rules for common serial devices
KERNEL=="ttyUSB[0-9]*", MODE="0666", GROUP="dialout"
KERNEL=="ttyACM[0-9]*", MODE="0666", GROUP="dialout"

# For cash drawer specific (if vendor/product IDs known)
# Uncomment and add your vendor/product IDs if needed
# SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", MODE="0666", GROUP="dialout"
EOF

# Reload udev rules
echo -e "${GREEN}Reloading udev rules...${NC}"
udevadm control --reload-rules
udevadm trigger

# Trigger permission fix for currently connected devices
echo -e "${GREEN}Applying permissions to currently connected devices...${NC}"
for dev in /dev/ttyUSB* /dev/ttyACM*; do
    if [ -e "$dev" ]; then
        chmod 666 "$dev" 2>/dev/null || true
        chgrp dialout "$dev" 2>/dev/null || true
        echo -e "${GREEN}  ✓ Fixed permissions for $dev${NC}"
    fi
done

# Create systemd service file
echo -e "${GREEN}Creating systemd service...${NC}"
cat > $SERVICE_FILE << EOF
[Unit]
Description=Cash Drawer Controller Service
After=graphical.target multi-user.target
Requires=graphical.target

[Service]
Type=simple
User=$SUDO_USER
Group=dialout
Environment=DISPLAY=:0
Environment=XAUTHORITY=/home/$SUDO_USER/.Xauthority
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u $SUDO_USER)/bus
ExecStart=/usr/bin/python3 $APP_DIR/app.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=graphical.target
EOF

# Reload systemd and enable service
systemctl daemon-reload
systemctl enable $APP_NAME.service

# Start the service immediately
echo -e "${GREEN}Starting service...${NC}"
systemctl start $APP_NAME.service

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Installation Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "${GREEN}✓ Permanent permissions configured${NC}"
echo -e "${GREEN}✓ Service installed and started${NC}"
echo -e "${GREEN}✓ No logout required!${NC}"
echo ""
echo -e "${YELLOW}Service Management Commands:${NC}"
echo "  Check status:  sudo systemctl status $APP_NAME"
echo "  Stop service:  sudo systemctl stop $APP_NAME"
echo "  Restart:       sudo systemctl restart $APP_NAME"
echo "  View logs:     sudo journalctl -u $APP_NAME -f"
echo ""
echo -e "${GREEN}The cash drawer controller is now running!${NC}"
echo -e "${GREEN}Look for the tray icon in your system panel.${NC}"
