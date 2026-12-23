#!/bin/bash
# run a script against server B
cd /home/vishnu/docgen-help-shots/scripts
BASE=http://localhost:5192 API=http://localhost:8022 WS=$(cat wsb.txt) node "$@"
