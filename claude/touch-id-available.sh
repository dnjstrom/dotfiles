# Exits 0 when a Touch ID sensor can answer sudo's system dialog (see
# security.pam.services.sudo_local): the laptop lid is open, or a Magic
# Keyboard with Touch ID is connected. Claude runs sudo directly then, and
# in a tmux split pane for a password otherwise.

if /usr/sbin/ioreg -r -k AppleClamshellState -d 1 |
  grep -q '"AppleClamshellState" = No'; then
  exit 0
fi

# Apple's product IDs (VendorID 76) for the Magic Keyboards with Touch ID:
# 0x029a and 0x029f (2021, without and with keypad), 0x0321 and 0x0322
# (2024, USB-C). Connected keyboards show up as HID event services.
/usr/sbin/ioreg -r -c AppleDeviceManagementHIDEventService -d 1 |
  awk '
    /"VendorID" = / { vendor = $NF }
    /"ProductID" = / { product = $NF }
    /^ *}$/ {
      if (vendor == 76 && (product == 666 || product == 671 || product == 801 || product == 802)) found = 1
      vendor = product = ""
    }
    END { exit !found }
  '
