"""Deterministic seeded option-position randomization with stable option IDs and zero answer leakage."""

from __future__ import annotations

import hashlib
import random

from .models import (
    OptionItem,
    PresentedOption,
    PresentedQuestion,
    QuestionSpec,
    ValidationError,
)


def _validate_question(question: QuestionSpec) -> OptionItem:
    if not question.question_id or not question.question_id.strip():
        raise ValidationError("question_id must be non-empty")
    if len(question.options) < 2:
        raise ValidationError("Question must define at least 2 options")
    if len(question.options) > 26:
        raise ValidationError("Question cannot exceed 26 options (A-Z)")

    seen_ids: set[str] = set()
    correct_opts: list[OptionItem] = []
    for opt in question.options:
        if not opt.option_id or not opt.option_id.strip():
            raise ValidationError("Every option must have a non-empty option_id")
        if opt.option_id in seen_ids:
            raise ValidationError(f"Duplicate option_id: {opt.option_id!r}")
        seen_ids.add(opt.option_id)
        if opt.is_correct:
            correct_opts.append(opt)

    if len(correct_opts) != 1:
        raise ValidationError(
            f"Question {question.question_id!r} must have exactly 1 correct option, got {len(correct_opts)}"
        )
    return correct_opts[0]


def present_question(question: QuestionSpec, seed: str) -> PresentedQuestion:
    if not isinstance(seed, str) or not seed:
        raise ValidationError("seed must be a non-empty string")
    _validate_question(question)

    digest = hashlib.sha256(f"{seed}:{question.question_id}".encode("utf-8")).digest()
    rng_seed = int.from_bytes(digest[:8], "big")
    rng = random.Random(rng_seed)

    # Sort canonically by option_id before shuffling so presentation depends only on (seed, question_id, options)
    ordered = sorted(question.options, key=lambda o: o.option_id)
    rng.shuffle(ordered)

    presented_options = [
        PresentedOption(label=chr(65 + idx), option_id=opt.option_id, text=opt.text)
        for idx, opt in enumerate(ordered)
    ]
    return PresentedQuestion(
        question_id=question.question_id,
        topic_id=question.topic_id,
        prompt=question.prompt,
        options=presented_options,
        seed=seed,
        source_ids=list(question.source_ids),
    )


def serialize_learner_payload(presented: PresentedQuestion) -> dict[str, object]:
    return {
        "question_id": presented.question_id,
        "topic_id": presented.topic_id,
        "prompt": presented.prompt,
        "seed": presented.seed,
        "source_ids": list(presented.source_ids),
        "options": [
            {
                "label": opt.label,
                "option_id": opt.option_id,
                "text": opt.text,
            }
            for opt in presented.options
        ],
    }


def grade_response(
    question: QuestionSpec,
    presented: PresentedQuestion,
    *,
    chosen_label: str | None = None,
    chosen_option_id: str | None = None,
) -> tuple[bool, str]:
    correct_opt = _validate_question(question)
    if presented.question_id != question.question_id:
        raise ValidationError(
            f"PresentedQuestion {presented.question_id!r} does not match QuestionSpec {question.question_id!r}"
        )

    if (chosen_label is None) == (chosen_option_id is None):
        raise ValidationError("Provide exactly one of chosen_label or chosen_option_id")

    label_to_id = {opt.label: opt.option_id for opt in presented.options}
    valid_ids = {opt.option_id for opt in question.options}
    presented_ids = {opt.option_id for opt in presented.options}
    if presented_ids != valid_ids:
        raise ValidationError("PresentedQuestion option_ids do not match QuestionSpec")

    if chosen_label is not None:
        if chosen_label not in label_to_id:
            raise ValidationError(f"Unknown chosen_label: {chosen_label!r}")
        resolved_id = label_to_id[chosen_label]
    else:
        assert chosen_option_id is not None
        if chosen_option_id not in valid_ids:
            raise ValidationError(f"Unknown chosen_option_id: {chosen_option_id!r}")
        resolved_id = chosen_option_id

    return (resolved_id == correct_opt.option_id), resolved_id
