#!/bin/sh
# Build the gateway for the Raspberry Pi (64-bit Linux, no C library needed) and for the Windows PC.
# Needs Go 1.26 or newer on the PATH (go.mod says 1.26.1). Run from this folder: ./build-pi.sh
set -e
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -trimpath -o kiln-gateway-linux-arm64 .
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -o kiln-gateway.exe .
ls -l kiln-gateway-linux-arm64 kiln-gateway.exe
