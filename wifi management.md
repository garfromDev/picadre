
## Vérifications des connexions wifi HW
`ip -br addr`
`nmcli device status`


## connecter un réseau au dongle par son adresse mac
`sudo nmcli connection add type wifi con-name "Bbox-Soeur" ifname "*" \
  ssid "NOM_DU_WIFI" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "MOT_DE_PASSE" \
  802-11-wireless.mac-address 18:D6:C7:1B:74:1F \
  connection.autoconnect yes`

## deconnecter le wifi interne 
`sudo nmcli connection modify "Livebox-7A70" connection.autoconnect no`

`sudo nmcli connection modify "preconfigured" connection.autoconnect no`
