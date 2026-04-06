"""Transaction builder — build + sign ERC-20 transfers without broadcasting.

The signed transaction proves the agent *could* execute on-chain.
Optionally broadcast to a local Anvil chain for testing.
"""

from __future__ import annotations

import logging
from typing import Any

from eth_account import Account
from web3 import Web3

from assecurity.config import settings

log = logging.getLogger(__name__)

ERC20_TRANSFER_ABI = [
    {
        "inputs": [
            {"name": "to", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "transfer",
        "outputs": [{"name": "", "type": "bool"}],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]


def _get_web3() -> Web3:
    return Web3(Web3.HTTPProvider(settings.world_chain_rpc_url))


def _get_account() -> Account:
    pk = settings.agent_wallet_private_key.get_secret_value()
    if not pk:
        raise ValueError("AGENT_WALLET_PRIVATE_KEY not configured")
    key = pk if pk.startswith("0x") else f"0x{pk}"
    return Account.from_key(key)


def build_erc20_transfer(
    to: str,
    amount_wei: int,
    token_address: str,
) -> dict[str, Any]:
    """Build an unsigned ERC-20 transfer transaction.

    Returns the raw transaction dict ready for signing.
    """
    w3 = _get_web3()
    account = _get_account()

    contract = w3.eth.contract(
        address=Web3.to_checksum_address(token_address),
        abi=ERC20_TRANSFER_ABI,
    )

    tx = contract.functions.transfer(
        Web3.to_checksum_address(to),
        amount_wei,
    ).build_transaction(
        {
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address),
            "gasPrice": w3.eth.gas_price,
            "chainId": settings.chain_id,
        }
    )

    return tx


def sign_transaction(tx: dict[str, Any]) -> dict[str, Any]:
    """Sign a transaction with the agent wallet. Does NOT broadcast.

    Returns metadata including the signed raw bytes for later broadcast.
    """
    account = _get_account()
    signed = account.sign_transaction(tx)

    return {
        "signed_tx_hex": signed.raw_transaction.hex(),
        "tx_hash": signed.hash.hex(),
        "from": account.address,
        "to": tx.get("to", ""),
        "chain_id": tx.get("chainId", settings.chain_id),
        "nonce": tx.get("nonce"),
        "gas": tx.get("gas"),
        "ready_to_broadcast": True,
    }


def broadcast_transaction(signed_tx_hex: str) -> dict[str, Any]:
    """Broadcast a signed transaction to the connected chain (Anvil for testing).

    Only use this on a local Anvil chain — never on mainnet without explicit intent.
    """
    w3 = _get_web3()
    raw = bytes.fromhex(signed_tx_hex.removeprefix("0x"))
    tx_hash = w3.eth.send_raw_transaction(raw)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

    return {
        "tx_hash": receipt["transactionHash"].hex(),
        "block_number": receipt["blockNumber"],
        "status": "success" if receipt["status"] == 1 else "reverted",
        "gas_used": receipt["gasUsed"],
    }


def build_and_sign_transfer(
    to: str,
    amount_wei: int,
    token_address: str,
) -> dict[str, Any]:
    """Convenience: build + sign in one call. Does NOT broadcast."""
    tx = build_erc20_transfer(to, amount_wei, token_address)
    signed = sign_transaction(tx)
    signed["unsigned_tx"] = {
        "to": tx.get("to"),
        "data": (
            tx.get("data", "").hex()
            if isinstance(tx.get("data"), bytes)
            else tx.get("data", "")
        ),
        "value": tx.get("value", 0),
        "gas": tx.get("gas"),
        "gasPrice": tx.get("gasPrice"),
    }
    return signed
