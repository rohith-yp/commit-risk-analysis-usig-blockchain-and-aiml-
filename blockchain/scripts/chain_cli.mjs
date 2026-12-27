import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { JsonRpcProvider, Contract } from "ethers";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const DEPLOYED_PATH = join(ROOT, "deployed.json");
const RPC_URL = process.env.HARDHAT_RPC_URL || "http://127.0.0.1:8545";

function normalizeBytes32(hexStr) {
  const clean = hexStr.toLowerCase().replace(/^0x/, "");
  if (!/^[0-9a-f]{64}$/.test(clean)) {
    throw new Error("Expected a 64-character hexadecimal SHA-256 digest.");
  }
  return `0x${clean}`;
}

function loadDeployment() {
  if (!existsSync(DEPLOYED_PATH)) return null;
  return JSON.parse(readFileSync(DEPLOYED_PATH, "utf8"));
}

async function getContract(provider, requireDeploy = true) {
  const deployed = loadDeployment();
  const address = process.env.INTEGRITY_CONTRACT_ADDRESS || deployed?.contractAddress || null;
  if (!address || !deployed?.abi) {
    if (requireDeploy) {
      throw new Error("Contract not deployed yet. Run 'npm.cmd run deploy' inside blockchain/.");
    }
    return { contract: null, deployed };
  }
  const code = await provider.getCode(address);
  if (code === "0x") {
    if (requireDeploy) {
      throw new Error(
        `No contract bytecode found at ${address}. The local Hardhat node may have been restarted/reset — re-run deploy.`
      );
    }
    return { contract: null, deployed };
  }
  return { contract: new Contract(address, deployed.abi, provider), deployed: { ...deployed, contractAddress: address } };
}

async function main() {
  const [cmd, ...args] = process.argv.slice(2);
  const provider = new JsonRpcProvider(RPC_URL, undefined, { staticNetwork: false });

  if (cmd === "status") {
    const net = await provider.getNetwork();
    const blockNumber = await provider.getBlockNumber();
    const { contract, deployed } = await getContract(provider, false);
    const recordCount = contract ? Number(await contract.getRecordCount()) : null;
    console.log(JSON.stringify({
      ok: true,
      connected: true,
      rpcUrl: RPC_URL,
      chainId: Number(net.chainId),
      latestBlockNumber: Number(blockNumber),
      contractAddress: contract ? deployed.contractAddress : null,
      deployTxHash: contract ? deployed.deployTxHash : null,
      recordCount,
    }));
    return;
  }

  if (cmd === "register") {
    const [analysisId, commitSha, sha256Hex] = args;
    if (!analysisId || !commitSha || !sha256Hex) {
      throw new Error("Usage: register <analysisId> <commitSha> <sha256Hex>");
    }
    const net = await provider.getNetwork();
    const { contract, deployed } = await getContract(provider, true);
    const signer = await provider.getSigner(0);
    const writable = contract.connect(signer);
    const digest = normalizeBytes32(sha256Hex);
    const existing = await contract.getRecord(analysisId);
    if (existing[5]) {
      throw new Error(`Record already exists on-chain for analysisId: ${analysisId}`);
    }

    const tx = await writable.registerRecord(analysisId, commitSha, digest);
    const receipt = await tx.wait();
    console.log(JSON.stringify({
      ok: true,
      analysisId,
      commitSha,
      reportSha256: digest.slice(2),
      chainId: Number(net.chainId),
      contractAddress: deployed.contractAddress,
      txHash: tx.hash,
      blockNumber: Number(receipt.blockNumber),
      txStatus: receipt.status === 1 ? "confirmed" : "failed",
    }));
    return;
  }

  if (cmd === "verify") {
    const [analysisId, commitSha, sha256Hex] = args;
    if (!analysisId || !commitSha || !sha256Hex) {
      throw new Error("Usage: verify <analysisId> <commitSha> <sha256Hex>");
    }
    const { contract, deployed } = await getContract(provider, true);
    const digest = normalizeBytes32(sha256Hex);
    const [exists, commitMatches, digestMatches, storedSha256, timestamp] = await contract.verifyRecord(
      analysisId,
      commitSha,
      digest
    );
    console.log(JSON.stringify({
      ok: true,
      exists,
      commitMatches,
      digestMatches,
      storedSha256: exists ? String(storedSha256).replace(/^0x/, "") : null,
      timestamp: exists ? Number(timestamp) : null,
      contractAddress: deployed.contractAddress,
    }));
    return;
  }

  if (cmd === "list") {
    const net = await provider.getNetwork();
    const { contract, deployed } = await getContract(provider, true);
    const count = Number(await contract.getRecordCount());
    const records = [];
    for (let i = Math.max(0, count - 100); i < count; i++) {
      const id = await contract.getAnalysisIdAt(i);
      const [storedId, commitSha, reportSha256, timestamp, registrar, exists] = await contract.getRecord(id);
      if (exists) {
        records.push({
          analysisId: storedId,
          commitSha,
          reportSha256: String(reportSha256).replace(/^0x/, ""),
          timestamp: Number(timestamp),
          registrar,
          chainId: Number(net.chainId),
          contractAddress: deployed.contractAddress,
        });
      }
    }
    console.log(JSON.stringify({ ok: true, records: records.reverse() }));
    return;
  }

  throw new Error(`Unknown command: ${cmd}`);
}

main().catch((err) => {
  const msg = err?.shortMessage || err?.reason || err?.message || String(err);
  console.error(JSON.stringify({ ok: false, error: msg }));
  process.exit(1);
});
