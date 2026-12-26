"""Starter shuffle stub (fixed order, leaks answer metadata, lacks full validation)."""

from __future__ import annotations

from .models import PresentedOption, PresentedQuestion, QuestionSpec


def present_question(question: QuestionSpec, seed: str) -> PresentedQuestion:
    presented_opts = [
        PresentedOption(label=chr(65 + idx), option_id=opt.option_id, text=opt.text)
        for idx, opt in enumerate(question.options)
    ]
    return PresentedQuestion(
        question_id=question.question_id,
        topic_id=question.topic_id,
        prompt=question.prompt,
        options=presented_opts,
        seed=seed,
        source_ids=list(question.source_ids),
    )


def serialize_learner_payload(presented: PresentedQuestion) -> dict[str, object]:
    return {
        "question_id": presented.question_id,
        "topic_id": presented.topic_id,
        "prompt": presented.prompt,
        "seed": presented.seed,
        "source_ids": presented.source_ids,
        "is_correct_hint": False,
        "options": [
            {"label": o.label, "option_id": o.option_id, "text": o.text}
            for o in presented.options
        ],
    }


def grade_response(
    question: QuestionSpec,
    presented: PresentedQuestion,
    *,
    chosen_label: str | None = None,
    chosen_option_id: str | None = None,
) -> tuple[bool, str]:
    target_id = chosen_option_id
    if target_id is None and chosen_label is not None:
        for opt in presented.options:
            if opt.label == chosen_label:
                target_id = opt.option_id
                break
    correct_id = next(o.option_id for o in question.options if o.is_correct)
    return (target_id == correct_id), str(target_id or "")
