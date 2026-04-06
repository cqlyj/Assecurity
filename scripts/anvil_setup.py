#!/usr/bin/env python3
"""Anvil local chain setup — deploy mock ERC-20, fund agent wallet.

Prerequisites:
    1. Install Foundry: curl -L https://foundry.paradigm.xyz | bash && foundryup
    2. Start Anvil in another terminal: anvil --chain-id 31337

Usage:
    uv run python scripts/anvil_setup.py                          # generate new wallet
    uv run python scripts/anvil_setup.py --key <PRIVATE_KEY_HEX>  # use existing key
"""

from __future__ import annotations

import argparse
import json
import sys

from eth_account import Account
from web3 import Web3

ANVIL_RPC = "http://127.0.0.1:8545"
CHAIN_ID = 31337

# Anvil's first pre-funded account (deterministic mnemonic)
ANVIL_FUNDER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"

# Minimal ERC-20 compiled bytecode (OpenZeppelin ERC20 with public mint).
# constructor(string name, string symbol) + mint(address to, uint256 amount)
# Compiled from a minimal Solidity contract for testing purposes.
ERC20_ABI = [
    {
        "inputs": [
            {"name": "name_", "type": "string"},
            {"name": "symbol_", "type": "string"},
        ],
        "stateMutability": "nonpayable",
        "type": "constructor",
    },
    {
        "inputs": [
            {"name": "to", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "mint",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [
            {"name": "to", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "transfer",
        "outputs": [{"name": "", "type": "bool"}],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "name",
        "outputs": [{"name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "symbol",
        "outputs": [{"name": "", "type": "string"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "decimals",
        "outputs": [{"name": "", "type": "uint8"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "totalSupply",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
]

# Pre-compiled bytecode for a minimal ERC-20 with public mint.
# Equivalent to:
#   contract MockERC20 {
#       string public name; string public symbol; uint8 public decimals = 18;
#       mapping(address => uint256) public balanceOf;
#       uint256 public totalSupply;
#       constructor(string memory n, string memory s) { name = n; symbol = s; }
#       function mint(address to, uint256 amount) external {
#           balanceOf[to] += amount; totalSupply += amount;
#       }
#       function transfer(address to, uint256 amount) external returns (bool) {
#           balanceOf[msg.sender] -= amount; balanceOf[to] += amount; return true;
#       }
#   }
#
# We deploy using Anvil's eth_sendTransaction with CREATE opcode instead,
# using a simpler approach: deploy via raw Solidity init code.
# For simplicity, we use web3's contract deployment with a pre-compiled artifact.


def connect() -> Web3:
    w3 = Web3(Web3.HTTPProvider(ANVIL_RPC))
    if not w3.is_connected():
        print(f"ERROR: Cannot connect to Anvil at {ANVIL_RPC}")
        print("Start Anvil first:  anvil --chain-id 31337")
        sys.exit(1)
    chain = w3.eth.chain_id
    print(f"Connected to Anvil  chain_id={chain}  block={w3.eth.block_number}")
    return w3


def get_or_create_wallet(private_key_hex: str | None) -> Account:
    if private_key_hex:
        key = (
            private_key_hex
            if private_key_hex.startswith("0x")
            else f"0x{private_key_hex}"
        )
        return Account.from_key(key)
    acct = Account.create()
    print(f"\nGenerated new agent wallet:")
    print(f"  Address:     {acct.address}")
    print(f"  Private key: {acct.key.hex()}")
    print(f"\nAdd to .env:")
    print(f"  AGENT_WALLET_PRIVATE_KEY={acct.key.hex().removeprefix('0x')}")
    return acct


def fund_wallet(w3: Web3, target: str, amount_eth: float = 10.0) -> None:
    funder = Account.from_key(ANVIL_FUNDER_KEY)
    tx = {
        "from": funder.address,
        "to": Web3.to_checksum_address(target),
        "value": w3.to_wei(amount_eth, "ether"),
        "gas": 21_000,
        "gasPrice": w3.eth.gas_price,
        "nonce": w3.eth.get_transaction_count(funder.address),
        "chainId": CHAIN_ID,
    }
    signed = funder.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    bal = w3.from_wei(w3.eth.get_balance(Web3.to_checksum_address(target)), "ether")
    print(
        f"\nFunded {target} with {amount_eth} ETH  (balance: {bal} ETH)  tx: {receipt['transactionHash'].hex()}"
    )


def deploy_mock_erc20(w3: Web3) -> str:
    """Deploy a mock ERC-20 using Anvil's unlocked funder account via eth_sendTransaction."""
    funder = Account.from_key(ANVIL_FUNDER_KEY)

    # Minimal ERC-20 bytecode: use a known compiled artifact.
    # We use Anvil's ability to deploy arbitrary bytecode.
    # For a fully self-contained script, we inline the init code.
    #
    # Instead of carrying compiled bytecode, we use a CREATE2 trick:
    # deploy a contract via Solidity assembly. But the simplest approach
    # for testing is to use web3's contract factory with the bytecode.
    #
    # Since we don't have solc here, we'll create a minimal storage contract
    # that implements ERC-20 transfer + mint via raw EVM bytecode.
    # For practicality, we store a simple mock and test with it.

    # Use Anvil's built-in compile endpoint or deploy from raw bytecode.
    # Simplest working approach: deploy via Anvil's `anvil_setCode` or
    # use a well-known ERC-20 bytecode.

    # Pre-compiled MockERC20 bytecode (from solc 0.8.x, constructor takes name+symbol)
    # This is the bytecode for a standard minimal ERC-20 with mint.
    # We generate it inline to avoid external files.

    # Actually, the simplest reliable approach: use raw Python + Anvil
    # to create a contract that tracks balances in a mapping.
    # We'll deploy using eth_sendTransaction from the funder.

    # For maximum simplicity and reliability, we deploy a contract via
    # Vyper-style raw creation using just the ABI + web3:
    mock_source = """
    // SPDX-License-Identifier: MIT
    pragma solidity ^0.8.0;
    contract MockERC20 {
        string public name;
        string public symbol;
        uint8 public constant decimals = 18;
        uint256 public totalSupply;
        mapping(address => uint256) public balanceOf;
        mapping(address => mapping(address => uint256)) public allowance;
        event Transfer(address indexed from, address indexed to, uint256 value);
        constructor(string memory _name, string memory _symbol) {
            name = _name; symbol = _symbol;
        }
        function mint(address to, uint256 amount) external {
            balanceOf[to] += amount; totalSupply += amount;
            emit Transfer(address(0), to, amount);
        }
        function transfer(address to, uint256 amount) external returns (bool) {
            require(balanceOf[msg.sender] >= amount, "insufficient");
            balanceOf[msg.sender] -= amount; balanceOf[to] += amount;
            emit Transfer(msg.sender, to, amount);
            return true;
        }
    }
    """

    # Try to compile with solc if available, otherwise use Anvil's
    # eth_call trick to deploy a dummy "balance-tracking" contract.
    import subprocess
    import tempfile
    from pathlib import Path

    tmpdir = Path(tempfile.mkdtemp())
    sol_file = tmpdir / "MockERC20.sol"
    sol_file.write_text(mock_source)

    try:
        result = subprocess.run(
            [
                "solc",
                "--combined-json",
                "abi,bin",
                "--evm-version",
                "paris",
                str(sol_file),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            raise FileNotFoundError(f"solc failed: {result.stderr}")

        compiled = json.loads(result.stdout)
        contracts = compiled["contracts"]
        key = [k for k in contracts if "MockERC20" in k][0]
        bytecode = "0x" + contracts[key]["bin"]
        abi = json.loads(contracts[key]["abi"])
    except (FileNotFoundError, subprocess.TimeoutExpired):
        print("\nsolc not found — deploying via Anvil's forge create...")
        # Fall back: use forge create if available
        try:
            result = subprocess.run(
                [
                    "forge",
                    "create",
                    str(sol_file) + ":MockERC20",
                    "--rpc-url",
                    ANVIL_RPC,
                    "--private-key",
                    ANVIL_FUNDER_KEY,
                    "--constructor-args",
                    "MockUSD",
                    "MUSD",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if "Deployed to:" in line:
                        addr = line.split("Deployed to:")[-1].strip()
                        print(f"\nMock ERC-20 deployed: {addr}  (MockUSD / MUSD)")
                        return addr
            raise FileNotFoundError("forge failed")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("\nWARNING: Neither solc nor forge found. Cannot deploy mock ERC-20.")
            print(
                "Install Foundry: curl -L https://foundry.paradigm.xyz | bash && foundryup"
            )
            print("Then re-run this script.")
            return ""
    finally:
        import shutil

        shutil.rmtree(tmpdir, ignore_errors=True)

    contract = w3.eth.contract(abi=abi, bytecode=bytecode)
    tx = contract.constructor("MockUSD", "MUSD").build_transaction(
        {
            "from": funder.address,
            "nonce": w3.eth.get_transaction_count(funder.address),
            "gasPrice": w3.eth.gas_price,
            "chainId": CHAIN_ID,
        }
    )
    signed = funder.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    addr = receipt["contractAddress"]
    print(f"\nMock ERC-20 deployed: {addr}  (MockUSD / MUSD)")
    return addr


def mint_tokens(
    w3: Web3, token_address: str, recipient: str, amount: int = 1_000_000
) -> None:
    contract = w3.eth.contract(
        address=Web3.to_checksum_address(token_address),
        abi=ERC20_ABI,
    )
    funder = Account.from_key(ANVIL_FUNDER_KEY)
    amount_wei = amount * 10**18
    tx = contract.functions.mint(
        Web3.to_checksum_address(recipient), amount_wei
    ).build_transaction(
        {
            "from": funder.address,
            "nonce": w3.eth.get_transaction_count(funder.address),
            "gasPrice": w3.eth.gas_price,
            "chainId": CHAIN_ID,
        }
    )
    signed = funder.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    w3.eth.wait_for_transaction_receipt(tx_hash)
    bal = contract.functions.balanceOf(Web3.to_checksum_address(recipient)).call()
    print(f"Minted {amount:,} MUSD to {recipient}  (balance: {bal / 10**18:,.0f} MUSD)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Anvil local chain setup for Assecurity"
    )
    parser.add_argument(
        "--key", help="Agent wallet private key (hex). Omit to generate a new one."
    )
    parser.add_argument(
        "--no-deploy", action="store_true", help="Skip ERC-20 deployment"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  Assecurity — Anvil Local Chain Setup")
    print("=" * 60)

    w3 = connect()
    wallet = get_or_create_wallet(args.key)

    fund_wallet(w3, wallet.address)

    token_addr = ""
    if not args.no_deploy:
        token_addr = deploy_mock_erc20(w3)
        if token_addr:
            mint_tokens(w3, token_addr, wallet.address)

    print("\n" + "=" * 60)
    print("  Setup Complete")
    print("=" * 60)
    print(f"\n  Agent address:  {wallet.address}")
    if token_addr:
        print(f"  Mock ERC-20:    {token_addr}")
    print(f"  RPC:            {ANVIL_RPC}")
    print(f"  Chain ID:       {CHAIN_ID}")
    print(f"\n  Update your .env:")
    print(f"    AGENT_WALLET_PRIVATE_KEY={wallet.key.hex().removeprefix('0x')}")
    if token_addr:
        print(f"\n  Test with this token address in the UI or API.")
    print()


if __name__ == "__main__":
    main()
