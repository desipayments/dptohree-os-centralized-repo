#!/bin/bash
# disable_printer.sh

echo "Disabling Ubuntu's default printer auto-configuration..."

# 1. Disable systemd printer services
sudo systemctl stop cups-browsed
sudo systemctl disable cups-browsed

# 2. Disable automatic printer discovery in CUPS
sudo cupsctl --no-share-printers
sudo cupsctl --no-remote-printers
sudo cupsctl --no-remote-admin

# 3. Disable avahi (mDNS/DNS-SD) printer discovery
sudo systemctl stop avahi-daemon
sudo systemctl disable avahi-daemon

# 4. Disable udev rules that auto-add printers
sudo mv /lib/udev/rules.d/70-printers.rules /lib/udev/rules.d/70-printers.rules.disabled 2>/dev/null
sudo mv /lib/udev/rules.d/80-printers.rules /lib/udev/rules.d/80-printers.rules.disabled 2>/dev/null

# 5. Disable CUPS auto-discovery in cups-browsed.conf
sudo sed -i 's/^BrowseRemoteProtocols.*/BrowseRemoteProtocols none/' /etc/cups/cups-browsed.conf 2>/dev/null
sudo sed -i 's/^BrowseLocalProtocols.*/BrowseLocalProtocols none/' /etc/cups/cups-browsed.conf 2>/dev/null
echo "BrowseRemoteProtocols none" | sudo tee -a /etc/cups/cups-browsed.conf
echo "BrowseLocalProtocols none" | sudo tee -a /etc/cups/cups-browsed.conf

# 6. Disable USB printer auto-installation in CUPS
sudo sed -i 's/^CreateIPPPrinterQueues.*/CreateIPPPrinterQueues No/' /etc/cups/cupsd.conf 2>/dev/null
echo "CreateIPPPrinterQueues No" | sudo tee -a /etc/cups/cupsd.conf

# 7. Prevent udev from triggering printer setup
sudo tee /etc/udev/rules.d/99-disable-printer-auto.rules << 'EOF'
# Disable automatic printer setup
SUBSYSTEM=="usb", ENV{ID_USB_PRINTER}=="1", ENV{PRINTER_AUTO}="0"
SUBSYSTEM=="usb", ATTR{manufacturer}=="*", ATTR{product}=="*Printer*", ENV{PRINTER_AUTO}="0"
EOF

# 8. Restart CUPS to apply changes
sudo systemctl restart cups
sudo systemctl restart cups-browsed 2>/dev/null

echo "========================================="
echo "Ubuntu printer auto-configuration disabled!"
echo "Your custom printer service will now handle all printer detection"
echo "========================================="