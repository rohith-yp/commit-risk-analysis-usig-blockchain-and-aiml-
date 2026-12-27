import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { JsonRpcProvider, ContractFactory } from "ethers";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const ARTIFACT_PATH = join(
  ROOT,
  "artifacts",
  "contracts",
  "CommitIntegrityRegistry.sol",
  "CommitIntegrityRegistry.json"
);
const DEPLOYED_PATH = join(ROOT, "deployed.json");
const RPC_URL = process.env.HARDHAT_RPC_URL || "http://127.0.0.1:8545";

async function main() {
  if (!existsSync(ARTIFACT_PATH)) {
    throw new Error(
      `Compiled artifact not found at ${ARTIFACT_PATH}. Run 'npm.cmd run compile' first.`
    );
  }
  const artifact = JSON.parse(readFileSync(ARTIFACT_PATH, "utf8"));
  const provider = new JsonRpcProvider(RPC_URL);
  const network = await provider.getNetwork();
  const signer = await provider.getSigner(0);

  const factory = new ContractFactory(artifact.abi, artifact.bytecode, signer);
  const contract = await factory.deploy();
  const deployTx = contract.deploymentTransaction();
  await contract.waitForDeployment();

  const contractAddress = await contract.getAddress();
  const receipt = deployTx ? await provider.getTransactionReceipt(deployTx.hash) : null;

  const info = {
    networkName: "Local Hardhat Network",
    rpcUrl: RPC_URL,
    chainId: Number(network.chainId),
    contractAddress,
    deployTxHash: deployTx ? deployTx.hash : null,
    blockNumber: receipt ? Number(receipt.blockNumber) : null,
    deployer: await signer.getAddress(),
    deployedAt: new Date().toISOString(),
    abi: artifact.abi,
  };

  writeFileSync(DEPLOYED_PATH, JSON.stringify(info, null, 2), "utf8");
  console.log(JSON.stringify({
    ok: true,
    networkName: info.networkName,
    chainId: info.chainId,
    contractAddress: info.contractAddress,
    deployTxHash: info.deployTxHash,
    blockNumber: info.blockNumber,
  }, null, 2));
}

main().catch((err) => {
  console.error(JSON.stringify({ ok: false, error: err?.message || String(err) }));
  process.exit(1);
});
