"""Risk scoring and evidence-based indicator generation using the existing ONNX model."""

from __future__ import annotations

import pandas as pd

from app.schemas.git_analysis import CommitMetricValues, RiskAssessment, RiskIndicator
from jit.artifacts import Scorer
from jit.features import RAW_FEATURES

MODEL_LIMITATIONS = [
    "Model predicts defect risk probability, not confirmed defects or security vulnerabilities.",
    "At threshold 0.5, precision on ApacheJIT test data is ~0.34 (roughly 2 of 3 flagged commits are clean).",
    "Trained on Apache Java projects (2003-2014) with SZZ-derived labels; scores on other repos are indicative only.",
    "Risk indicators are heuristic explanations from commit metrics and Git history, not model-internal SHAP attributions.",
]


def classify_risk_level(score: float) -> str:
    if score >= 0.70:
        return "high"
    if score >= 0.40:
        return "medium"
    return "low"


def build_risk_indicators(metrics: CommitMetricValues) -> list[RiskIndicator]:
    """Generate transparent, evidence-based indicators directly from the 12 commit metrics."""
    indicators: list[RiskIndicator] = []
    churn = metrics.la + metrics.ld

    if churn >= 1000:
        indicators.append(RiskIndicator(
            code="very_large_churn", severity="high",
            message=f"Very large change ({churn} lines added/deleted).",
            metric="total_churn", value=churn,
        ))
    elif churn >= 300:
        indicators.append(RiskIndicator(
            code="large_churn", severity="medium",
            message=f"Large change ({churn} lines added/deleted).",
            metric="total_churn", value=churn,
        ))

    if metrics.nf >= 15:
        indicators.append(RiskIndicator(
            code="many_files", severity="high",
            message=f"Touched {metrics.nf} files in one commit.",
            metric="nf", value=metrics.nf,
        ))
    elif metrics.nf >= 8:
        indicators.append(RiskIndicator(
            code="moderate_file_spread", severity="medium",
            message=f"Touched {metrics.nf} files across {metrics.nd} directories.",
            metric="nf", value=metrics.nf,
        ))

    if metrics.ns >= 3:
        indicators.append(RiskIndicator(
            code="cross_subsystem", severity="high",
            message=f"Broad change spanning {metrics.ns} top-level subsystems.",
            metric="ns", value=metrics.ns,
        ))
    elif metrics.ns == 2:
        indicators.append(RiskIndicator(
            code="multi_subsystem", severity="info",
            message="Change spans 2 top-level subsystems (asexp uses dataset median 0.5).",
            metric="ns", value=metrics.ns,
        ))

    if metrics.ent >= 2.5:
        indicators.append(RiskIndicator(
            code="high_entropy", severity="high",
            message=f"Changes are widely diffused across files (entropy {metrics.ent:.2f}).",
            metric="ent", value=round(metrics.ent, 3),
        ))
    elif metrics.ent >= 1.5:
        indicators.append(RiskIndicator(
            code="elevated_entropy", severity="medium",
            message=f"Elevated change diffusion across files (entropy {metrics.ent:.2f}).",
            metric="ent", value=round(metrics.ent, 3),
        ))

    if metrics.nuc >= 20:
        indicators.append(RiskIndicator(
            code="high_prior_churn", severity="medium",
            message=f"Touched files average {metrics.nuc:.1f} prior changes (active hotspot area).",
            metric="nuc", value=round(metrics.nuc, 2),
        ))

    if metrics.ndev >= 5:
        indicators.append(RiskIndicator(
            code="many_prior_authors", severity="medium",
            message=f"High coordination surface: {metrics.ndev:.1f} distinct prior authors per file.",
            metric="ndev", value=round(metrics.ndev, 2),
        ))

    if metrics.nuc > 0 and metrics.age < 3:
        indicators.append(RiskIndicator(
            code="recently_modified", severity="info",
            message=f"Files were modified recently (avg age {metrics.age:.1f} days).",
            metric="age", value=round(metrics.age, 2),
        ))

    if metrics.aexp < 5:
        indicators.append(RiskIndicator(
            code="low_author_experience", severity="medium",
            message=f"Author has limited prior history in this repo ({int(metrics.aexp)} prior commits).",
            metric="aexp", value=int(metrics.aexp),
        ))

    if metrics.ns == 1 and metrics.aexp >= 5 and metrics.asexp < 2:
        indicators.append(RiskIndicator(
            code="unfamiliar_subsystem", severity="medium",
            message=f"Author has little prior experience in this subsystem ({int(metrics.asexp)} commits).",
            metric="asexp", value=int(metrics.asexp),
        ))

    return indicators


def score_metrics(metrics: CommitMetricValues, scorer: Scorer, metadata: dict) -> RiskAssessment:
    """Score real Git-derived metrics with the existing ONNX Scorer (read-only reuse)."""
    row = metrics.model_dump()
    frame = pd.DataFrame([row], columns=RAW_FEATURES)
    raw_score = float(scorer.score(frame)[0])
    threshold = float(metadata["threshold"])
    return RiskAssessment(
        risk_score=round(raw_score, 4),
        is_risky=raw_score >= threshold,
        risk_level=classify_risk_level(raw_score),
        threshold=threshold,
        model_version=str(metadata["model_version"]),
        risk_indicators=build_risk_indicators(metrics),
        model_limitations=list(MODEL_LIMITATIONS),
    )


def score_metrics_batch(
    metrics_list: list[CommitMetricValues],
    scorer: Scorer,
    metadata: dict,
) -> list[RiskAssessment]:
    """Batch-score multiple commits efficiently in a single ONNX Runtime call."""
    if not metrics_list:
        return []
    rows = [m.model_dump() for m in metrics_list]
    frame = pd.DataFrame(rows, columns=RAW_FEATURES)
    raw_scores = scorer.score(frame)
    threshold = float(metadata["threshold"])
    model_version = str(metadata["model_version"])
    results: list[RiskAssessment] = []
    for m, score_val in zip(metrics_list, raw_scores):
        s = float(score_val)
        results.append(
            RiskAssessment(
                risk_score=round(s, 4),
                is_risky=s >= threshold,
                risk_level=classify_risk_level(s),
                threshold=threshold,
                model_version=model_version,
                risk_indicators=build_risk_indicators(m),
                model_limitations=list(MODEL_LIMITATIONS),
            )
        )
    return results
