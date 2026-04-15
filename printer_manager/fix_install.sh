# Reinstall CUPS to restore missing configs
sudo apt-get install --reinstall cups cups-daemon cups-client cups-common

# Restore default CUPS configuration
sudo cp /usr/share/cups/cupsd.conf.default /etc/cups/cupsd.conf
sudo cp /usr/share/cups/cups-files.conf.default /etc/cups/cups-files.conf

# Set proper permissions
sudo chown root:lp /etc/cups/cupsd.conf
sudo chmod 640 /etc/cups/cupsd.conf

# Restart CUPS
sudo systemctl unmask cups
sudo systemctl enable cups
sudo systemctl restart cups


