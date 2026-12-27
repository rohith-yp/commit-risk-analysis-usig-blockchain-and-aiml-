import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { JsonRpcProvider, ContractFactory } from "ethers";

const HERE = dirname(fileURLToPath(import.meta.url));
const ARTIFACT = JSON.parse(
  readFileSync(
    join(HERE, "..", "artifacts", "contracts", "CommitIntegrityRegistry.sol", "CommitIntegrityRegistry.json"),
    "utf8"
  )
);
const RPC_URL = process.env.HARDHAT_RPC_URL || "http://127.0.0.1:8545";

async function run() {
  const provider = new JsonRpcProvider(RPC_URL);
  const signer = await provider.getSigner(0);
  const factory = new ContractFactory(ARTIFACT.abi, ARTIFACT.bytecode, signer);
  const contract = await factory.deploy();
  await contract.waitForDeployment();
  console.log("1. Contract deployed at:", await contract.getAddress());

  const aid = `test-${Date.now()}`;
  const commitSha = "9cc1fa6b0272ce0c2f2dc8d3eac0f443584f03c2";
  const goodDigest = "0x" + "a".repeat(64);
  const badDigest = "0x" + "b".repeat(64);

  const tx = await contract.registerRecord(aid, commitSha, goodDigest);
  const receipt = await tx.wait();
  assert.equal(receipt.status, 1);
  console.log("2. Registered record tx:", tx.hash, "block:", receipt.blockNumber);

  const rec = await contract.getRecord(aid);
  assert.equal(rec[5], true);
  assert.equal(rec[1], commitSha);
  assert.equal(rec[2], goodDigest);
  console.log("3. Retrieved record matches.");

  const vGood = await contract.verifyRecord(aid, commitSha, goodDigest);
  assert.deepEqual([vGood[0], vGood[1], vGood[2]], [true, true, true]);
  console.log("4. Valid digest verification PASSED.");

  const vBad = await contract.verifyRecord(aid, commitSha, badDigest);
  assert.deepEqual([vBad[0], vBad[1], vBad[2]], [true, true, false]);
  console.log("5. Tampered digest rejection PASSED.");

  const vWrongSha = await contract.verifyRecord(aid, "0000000000000000000000000000000000000000", goodDigest);
  assert.deepEqual([vWrongSha[0], vWrongSha[1], vWrongSha[2]], [true, false, true]);
  console.log("6. Wrong commit SHA rejection PASSED.");

  let dupRejected = false;
  try {
    await contract.registerRecord(aid, commitSha, goodDigest);
  } catch {
    dupRejected = true;
  }
  assert.equal(dupRejected, true);
  console.log("7. Duplicate registration rejection PASSED.");

  const vMissing = await contract.verifyRecord("missing-id-xyz", commitSha, goodDigest);
  assert.equal(vMissing[0], false);
  console.log("8. Missing record detection PASSED.");

  console.log("ALL 8 BLOCKCHAIN CONTRACT TESTS PASSED.");
}

run().catch((err) => {
  console.error("TEST FAILED:", err);
  process.exit(1);
});
