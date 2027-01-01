#!/usr/bin/env python3
"""Read-only TreasuryObservatory snapshot via Foundry cast; no signing."""
import argparse
import json
import re
import subprocess

# observe() ABI: static Overview tuple, followed by a dynamic array of static Position tuples.
OVERVIEW = (
    "chainId blockNumber timestamp vaultAddress:address managerAddress:address underlying:address "
    "governance:address executor:address guardian:address paused:bool configurationNonce status "
    "vaultIdle managerIdle managerNAV vaultNAV availableLiquidity totalShares oneShareValue idleTarget idleWeightBps"
).split()
POSITION = (
    "adapter:address liquidityGroup:bytes32 status targetWeightBps currentWeightBps cap targetAssets "
    "nav liquid automaticLiquidity minimumDeposit maxDeposit externalUnits hasPosition:bool "
    "supplied recalled pnlNonnegative:bool pnlMagnitude"
).split()
OV_FLAGS = {
    "managerNAV": 1, "idleTarget": 1, "vaultNAV": 2, "availableLiquidity": 4,
    "oneShareValue": 8,
}
POS_FLAGS = {
    "nav": 1, "liquid": 2, "maxDeposit": 4, "minimumDeposit": 8,
    "liquidityGroup": 16, "externalUnits": 32, "hasPosition": 64,
    "pnlNonnegative": 128, "pnlMagnitude": 128, "targetAssets": 256, "currentWeightBps": 512,
}


def decode_tuple(words, fields):
    result = {}
    for word, field in zip(words, fields):
        name, _, kind = field.partition(":")
        n = int(word, 16)
        if kind == "address":
            if n >> 160:
                raise ValueError("Noncanonical address")
            value = "0x" + word[-40:]
        elif kind == "bytes32":
            value = "0x" + word
        elif kind == "bool":
            if n not in (0, 1):
                raise ValueError("Noncanonical boolean")
            value = bool(n)
        else:
            # Decimal strings preserve precision for JavaScript consumers.
            value = str(n)
        result[name] = value
    return result


def decode(raw):
    if not re.fullmatch(r"0x(?:[0-9a-fA-F]{64})+", raw):
        raise ValueError("Expected raw ABI words")
    words = [raw[i:i+64] for i in range(2, len(raw), 64)]
    n, m = len(OVERVIEW), len(POSITION)
    if len(words) < n + 2 or int(words[n], 16) != (n + 1) * 32:
        raise ValueError("Unexpected observe() ABI offset")
    length = int(words[n + 1], 16)
    if len(words) != n + 2 + length * m:
        raise ValueError("Unexpected observe() ABI length")
    overview = decode_tuple(words[:n], OVERVIEW)
    positions = [decode_tuple(words[n+2+i*m:n+2+(i+1)*m], POSITION) for i in range(length)]
    status = int(overview["status"])
    for field, bit in OV_FLAGS.items():
        if not status & bit:
            overview[field] = None
    for pos in positions:
        for field, bit in POS_FLAGS.items():
            if not int(pos["status"]) & bit:
                pos[field] = None
        if not status & 16:
            pos["automaticLiquidity"] = None
    return {"overview": overview, "positions": positions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", required=True)
    parser.add_argument("--observatory", required=True)
    parser.add_argument("--block", help="Optional explicit block number/tag; defaults to a resolved latest block")
    args = parser.parse_args()
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", args.observatory):
        parser.error("Expected an observatory contract address")

    def cast(*parts):
        return subprocess.check_output(["cast", *parts, "--rpc-url", args.rpc_url], text=True).strip()

    block = args.block or cast("block-number")
    raw = cast("call", "--block", block, args.observatory, "--data", "0x14fc78fc")
    snapshot = decode(raw)
    snapshot["observatory"] = args.observatory
    print(json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
