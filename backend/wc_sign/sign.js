/**
 * WalletConnect: request EIP-712 signature for Hyperliquid approveBuilderFee.
 * Usage: BUILDER=0x... [TESTNET=1] node sign.js
 * Stdout: line 1 = connection URI, line 2 = JSON { address, signature: { r, s, v }, nonce }
 */
import fs from "fs";
import { SignClient } from "@walletconnect/sign-client";

const CHAIN_ID = 421614; // 0x66eee — domain EIP-712; MetaMask сверяет active chain с ним, поэтому сессия и запрос тоже 421614
const EIP155_421614 = `eip155:${CHAIN_ID}`;

const builder = (process.env.BUILDER || "").trim().toLowerCase();
const testnet = process.env.TESTNET === "1" || process.env.TESTNET === "true";
const hyperliquidChain = testnet ? "Testnet" : "Mainnet";
const projectId = process.env.WALLETCONNECT_PROJECT_ID;

if (!builder || !builder.startsWith("0x") || builder.length !== 42) {
  console.error("Set BUILDER=0x... (42-char address)");
  process.exit(1);
}
if (!projectId) {
  console.error("Set WALLETCONNECT_PROJECT_ID (from cloud.walletconnect.com)");
  process.exit(1);
}

const domain = {
  name: "HyperliquidSignTransaction",
  version: "1",
  chainId: CHAIN_ID,
  verifyingContract: "0x0000000000000000000000000000000000000000",
};

const types = {
  "HyperliquidTransaction:ApproveBuilderFee": [
    { name: "hyperliquidChain", type: "string" },
    { name: "maxFeeRate", type: "string" },
    { name: "builder", type: "address" },
    { name: "nonce", type: "uint64" },
  ],
};

async function main() {
  const client = await SignClient.init({ projectId });

  const { uri, approval } = await client.connect({
    requiredNamespaces: {
      eip155: {
        methods: ["eth_signTypedData_v4", "eth_signTypedData"],
        chains: [EIP155_421614],
        events: ["accountsChanged", "chainChanged"],
      },
    },
  });

  if (!uri) {
    console.error("No URI from WalletConnect");
    process.exit(1);
  }
  fs.writeSync(1, uri + "\n");

  const session = await approval();
  const accounts = session.namespaces.eip155?.accounts || [];
  if (!accounts.length) {
    console.error("[WC] No account in session. namespaces.eip155=", JSON.stringify(session.namespaces.eip155));
    process.exit(1);
  }
  const account = accounts[0];
  // account format: eip155:chainId:0xaddress (CAIP-10)
  const parts = account.split(":");
  const address = parts[2];
  const sessionChainId = parts[1];
  console.error("[WC] Session approved. account=" + account + " sessionChainId=" + sessionChainId + " (need 421614 for HL)");
  if (sessionChainId && String(sessionChainId) !== String(CHAIN_ID)) {
    console.error("[WC] Wrong chain at connection. Session is " + sessionChainId + ", required " + CHAIN_ID + " (Arbitrum Sepolia). Reconnect with Sepolia selected.");
    process.exit(1);
  }
  const nonce = Math.floor(Date.now());

  const message = {
    hyperliquidChain,
    maxFeeRate: "0.01%",
    builder,
    nonce,
  };

  const typedData = {
    types: { ...types, EIP712Domain: [
      { name: "name", type: "string" },
      { name: "version", type: "string" },
      { name: "chainId", type: "uint256" },
      { name: "verifyingContract", type: "address" },
    ]},
    primaryType: "HyperliquidTransaction:ApproveBuilderFee",
    domain,
    message,
  };

  // Request and domain must both be 421614 (wallet checks they match).
  console.error("[WC] Sending eth_signTypedData_v4 chainId=" + EIP155_421614);
  let raw;
  try {
    raw = await client.request({
      topic: session.topic,
      chainId: EIP155_421614,
      request: {
        method: "eth_signTypedData_v4",
        params: [address, typedData],
      },
    });
  } catch (err) {
    console.error("[WC] client.request failed:", err?.message || String(err), "code=" + (err?.code ?? ""), "data=" + (err?.data ? JSON.stringify(err.data).slice(0, 200) : ""));
    throw err;
  }
  console.error("[WC] Got response from wallet typeof=" + typeof raw);

  // WalletConnect may return: string, or { result: "0x..." }, or array [sig]
  let sig = null;
  if (typeof raw === "string") {
    sig = raw;
  } else if (raw && typeof raw.result !== "undefined") {
    sig = raw.result;
  } else if (Array.isArray(raw) && raw.length > 0) {
    sig = raw[0];
  } else if (raw && typeof raw === "object") {
    sig = raw.signature || raw.sig;
  }
  if (typeof sig !== "string" || !sig.startsWith("0x") || sig.length < 132) {
    const preview = raw != null ? JSON.stringify(raw).slice(0, 300) : "null";
    console.error("[WC] Unexpected signature format. typeof(raw)=" + typeof raw + " preview=" + preview);
    process.exit(1);
  }
  const r = "0x" + sig.slice(2, 66);
  const s = "0x" + sig.slice(66, 130);
  const v = parseInt(sig.slice(130, 132), 16);
  const out = { address, signature: { r, s, v }, nonce };
  const line = JSON.stringify(out) + "\n";
  fs.writeSync(1, line);
  console.error("[WC] Signed OK address=" + address.slice(0, 10) + "...");
}

main().catch((e) => {
  console.error("[WC] Fatal:", e?.message || String(e));
  if (e?.stack) console.error(e.stack);
  process.exit(1);
});
