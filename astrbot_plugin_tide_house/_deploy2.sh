set -x
D=/opt/qqbot/astrbot-data/plugins/astrbot_plugin_tide_house
rm -rf "$D.tmp"
mkdir -p "$D.tmp"
tar -xzf /opt/qqbot/astrbot-data/tmp/tidehouse.tar.gz -C "$D.tmp"
rm -rf "$D"
mv "$D.tmp" "$D"
find "$D" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null
chown -R root:root "$D"
docker restart astrbot
echo DEPLOY_DONE