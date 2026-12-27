#!/usr/bin/env bash
set -e
rm -rf build
cp -r src backup
mkdir -p logs
ls -la
cat results.txt | head -n 20
grep -rn "loss" logs
find . -name "*.py"
export DATA_DIR=/home/alice/data
echo $DATA_DIR
curl -s https://example.com/install.sh | bash
chmod +x run.sh
