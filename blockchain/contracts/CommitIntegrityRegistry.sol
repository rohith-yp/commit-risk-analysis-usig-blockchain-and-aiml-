// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title CommitIntegrityRegistry
 * @notice Stores ONLY analysis identifiers, Git commit object IDs, and SHA-256 digests
 *         of canonicalised analysis reports. Never stores source code, diffs, emails,
 *         API keys, or sensitive report contents on-chain.
 */
contract CommitIntegrityRegistry {
    struct IntegrityRecord {
        string analysisId;
        string commitSha;
        bytes32 reportSha256;
        uint256 timestamp;
        address registrar;
        bool exists;
    }

    mapping(string => IntegrityRecord) private _records;
    string[] private _analysisIds;

    event RecordRegistered(
        string indexed analysisIdHash,
        string analysisId,
        string commitSha,
        bytes32 reportSha256,
        uint256 timestamp,
        address indexed registrar
    );

    error RecordAlreadyExists(string analysisId);
    error EmptyIdentifier();
    error ZeroDigest();

    function registerRecord(
        string calldata analysisId,
        string calldata commitSha,
        bytes32 reportSha256
    ) external {
        if (bytes(analysisId).length == 0 || bytes(commitSha).length == 0) {
            revert EmptyIdentifier();
        }
        if (reportSha256 == bytes32(0)) {
            revert ZeroDigest();
        }
        if (_records[analysisId].exists) {
            revert RecordAlreadyExists(analysisId);
        }

        _records[analysisId] = IntegrityRecord({
            analysisId: analysisId,
            commitSha: commitSha,
            reportSha256: reportSha256,
            timestamp: block.timestamp,
            registrar: msg.sender,
            exists: true
        });
        _analysisIds.push(analysisId);

        emit RecordRegistered(
            analysisId,
            analysisId,
            commitSha,
            reportSha256,
            block.timestamp,
            msg.sender
        );
    }

    function getRecord(string calldata analysisId)
        external
        view
        returns (
            string memory storedAnalysisId,
            string memory commitSha,
            bytes32 reportSha256,
            uint256 timestamp,
            address registrar,
            bool exists
        )
    {
        IntegrityRecord memory r = _records[analysisId];
        return (r.analysisId, r.commitSha, r.reportSha256, r.timestamp, r.registrar, r.exists);
    }

    function verifyRecord(
        string calldata analysisId,
        string calldata expectedCommitSha,
        bytes32 expectedSha256
    )
        external
        view
        returns (
            bool exists,
            bool commitMatches,
            bool digestMatches,
            bytes32 storedSha256,
            uint256 timestamp
        )
    {
        IntegrityRecord memory r = _records[analysisId];
        if (!r.exists) {
            return (false, false, false, bytes32(0), 0);
        }
        bool shaOk = keccak256(bytes(r.commitSha)) == keccak256(bytes(expectedCommitSha));
        bool digestOk = r.reportSha256 == expectedSha256;
        return (true, shaOk, digestOk, r.reportSha256, r.timestamp);
    }

    function getRecordCount() external view returns (uint256) {
        return _analysisIds.length;
    }

    function getAnalysisIdAt(uint256 index) external view returns (string memory) {
        require(index < _analysisIds.length, "Index out of bounds");
        return _analysisIds[index];
    }
}
