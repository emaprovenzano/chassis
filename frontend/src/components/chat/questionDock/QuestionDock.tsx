import "./QuestionDock.scss";
import { useState, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { Check, Question as QuestionIcon } from "@phosphor-icons/react";
import type { Question, QuestionItem } from "@/globals/ts/types/ResInterfaces";
import { sendMessage } from "@/services/SessionsService";
import { OpRes } from "@/utils/enums/ActionOps";
import Tabs from "@/components/ui/tabs/Tabs";
import Badge from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";

interface AnswerState {
  /** Chosen option indexes, in option order. */
  selected: number[];
  /** Whether the Other row is selected. */
  other: boolean;
  text: string;
}

interface QuestionDockProps {
  sessionId: string;
  question: Question;
  /** A turn is running: the answer waits for it to finish. */
  busy: boolean;
  /** A channel draft is waiting: the box starts closed so the two fit. */
  hasDrafts?: boolean;
}

function emptyAnswers(question: Question): AnswerState[] {
  return question.questions.map(() => ({
    selected: [],
    other: false,
    text: "",
  }));
}

function isAnswered(answer: AnswerState): boolean {
  return (
    answer.selected.length > 0 || (answer.other && answer.text.trim() !== "")
  );
}

function answerLine(item: QuestionItem, answer: AnswerState): string {
  const parts: string[] = [];
  if (item.multiple) {
    for (const index of [...answer.selected].sort((a, b) => a - b)) {
      const option = item.options[index];
      if (option) {
        parts.push(option.label);
      }
    }
  } else {
    const option = answer.selected.length
      ? item.options[answer.selected[0]]
      : undefined;
    if (option && !answer.other) {
      parts.push(option.label);
    }
  }
  if (answer.other && answer.text.trim() !== "") {
    parts.push(answer.text.trim());
  }
  return parts.join(", ");
}

/** The user message the answers become: one plain-text block per question. */
function questionAnswerMessage(
  questions: QuestionItem[],
  answers: AnswerState[]
): string {
  return questions
    .map((item, index) => {
      const answer = answers[index] ?? {
        selected: [],
        other: false,
        text: "",
      };
      return `${item.question}\n${answerLine(item, answer)}`;
    })
    .join("\n\n");
}

/**
 * The agent's pending question above the composer: one or more questions, with options and an
 * always-present Other field. Choosing never sends; the answers go as one ordinary user message.
 */
export default function QuestionDock({
  sessionId,
  question,
  busy,
  hasDrafts = false,
}: QuestionDockProps) {
  const { t } = useTranslation("chat");
  const [shownId, setShownId] = useState(question.id);
  const [answers, setAnswers] = useState<AnswerState[]>(() =>
    emptyAnswers(question)
  );
  const [active, setActive] = useState(0);
  const [seenDrafts, setSeenDrafts] = useState(hasDrafts);
  const [closedByUser, setClosedByUser] = useState(false);
  const [openedFromBadge, setOpenedFromBadge] = useState(false);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);

  if (shownId !== question.id) {
    setShownId(question.id);
    setAnswers(emptyAnswers(question));
    setActive(0);
    setSeenDrafts(hasDrafts);
    setClosedByUser(false);
    setOpenedFromBadge(false);
    setSending(false);
    setSent(false);
  }
  if (seenDrafts !== hasDrafts) {
    setSeenDrafts(hasDrafts);
    if (hasDrafts) {
      setOpenedFromBadge(false);
    }
  }

  const title =
    question.questions.length === 1
      ? t("questionDock.title_one")
      : t("questionDock.title_other", { count: question.questions.length });
  const hasTabs = question.questions.length > 1;
  const activeQuestion = Math.min(active, question.questions.length - 1);
  const canSend =
    !busy &&
    !sending &&
    !sent &&
    answers.length === question.questions.length &&
    answers.every(isAnswered);

  function updateAnswer(
    index: number,
    change: (answer: AnswerState) => AnswerState
  ) {
    setAnswers((previous) =>
      previous.map((answer, at) => (at === index ? change(answer) : answer))
    );
  }

  function chooseOption(questionIndex: number, optionIndex: number) {
    const item = question.questions[questionIndex];
    updateAnswer(questionIndex, (answer) => {
      if (item.multiple) {
        return {
          ...answer,
          selected: answer.selected.includes(optionIndex)
            ? answer.selected.filter((at) => at !== optionIndex)
            : [...answer.selected, optionIndex],
        };
      }
      return { ...answer, selected: [optionIndex], other: false, text: "" };
    });
  }

  function setOther(questionIndex: number, checked: boolean) {
    const item = question.questions[questionIndex];
    updateAnswer(questionIndex, (answer) => ({
      ...answer,
      other: checked,
      selected: checked && !item.multiple ? [] : answer.selected,
    }));
  }

  function typeOther(questionIndex: number, value: string) {
    const item = question.questions[questionIndex];
    updateAnswer(questionIndex, (answer) => ({
      ...answer,
      text: value,
      other: value !== "" ? true : answer.other,
      selected: value !== "" && !item.multiple ? [] : answer.selected,
    }));
  }

  async function send() {
    if (!canSend) {
      return;
    }
    setSending(true);
    try {
      const result = await sendMessage(
        sessionId,
        questionAnswerMessage(question.questions, answers)
      );
      if (result === OpRes.success) {
        setSent(true);
      }
    } catch {
      // sendMessage reports its own toast: the box and its choices stay.
    } finally {
      setSending(false);
    }
  }

  function handleOtherKey(event: KeyboardEvent<HTMLInputElement>) {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }
    event.preventDefault();
    if (canSend) {
      void send();
    }
  }

  if (sent) {
    return null;
  }

  const closed = closedByUser || (hasDrafts && !openedFromBadge);
  if (closed) {
    return (
      <div className="draft-dock question-dock question-dock--closed">
        <div className="question-dock__reopen">
          <Badge
            variant="attention"
            dot="attention"
            pulse
            onClick={() => {
              setClosedByUser(false);
              setOpenedFromBadge(true);
            }}
          >
            {t("questionDock.reopen")}
          </Badge>
        </div>
      </div>
    );
  }

  return (
    <div className="draft-dock question-dock" role="region" aria-label={title}>
      <div className="draft-dock__box question-dock__box">
        <div className="draft-dock__head question-dock__head">
          <span className="tcard__icon">
            <QuestionIcon className="ic" aria-hidden="true" />
          </span>
          <span className="tcard__name">{title}</span>
        </div>
        {hasTabs && (
          <div className="question-dock__tabs">
            <Tabs
              variant="panel"
              items={question.questions.map((item, index) => ({
                id: String(index),
                label: item.header,
                title: item.header,
                badge: isAnswered(answers[index]) ? (
                  <Check
                    className="ic question-dock__check"
                    aria-hidden="true"
                  />
                ) : undefined,
              }))}
              value={String(activeQuestion)}
              onChange={(next) => setActive(Number(next))}
              label={title}
              idPrefix={`question-tab-${question.id}`}
            />
          </div>
        )}
        <div className="question-dock__body">
          {question.questions.map((item, questionIndex) => {
            const answer = answers[questionIndex] ?? {
              selected: [],
              other: false,
              text: "",
            };
            const selected = questionIndex === activeQuestion;
            const name = `question-${question.id}-${questionIndex}`;
            return (
              <div
                key={questionIndex}
                className="question-dock__panel"
                id={
                  hasTabs
                    ? `question-panel-${question.id}-${questionIndex}`
                    : undefined
                }
                role={hasTabs ? "tabpanel" : undefined}
                aria-labelledby={
                  hasTabs
                    ? `question-tab-${question.id}-${questionIndex}`
                    : undefined
                }
                hidden={!selected}
              >
                <fieldset className="question-dock__question">
                  <legend className="question-dock__prompt">
                    {item.question}
                  </legend>
                  <div className="question-dock__options">
                    {item.options.map((option, optionIndex) => {
                      const chosen = answer.selected.includes(optionIndex);
                      return (
                        <label
                          key={optionIndex}
                          className={`question-dock__option${chosen ? " is-chosen" : ""}`}
                        >
                          <input
                            type={item.multiple ? "checkbox" : "radio"}
                            name={name}
                            checked={chosen}
                            onChange={() =>
                              chooseOption(questionIndex, optionIndex)
                            }
                          />
                          <span className="question-dock__option-text">
                            <span className="question-dock__option-label">
                              {option.label}
                            </span>
                            {option.description && (
                              <span className="question-dock__option-desc">
                                {option.description}
                              </span>
                            )}
                          </span>
                        </label>
                      );
                    })}
                    <div
                      className={`question-dock__option question-dock__other${answer.other ? " is-chosen" : ""}`}
                    >
                      <label className="question-dock__other-pick">
                        <input
                          type={item.multiple ? "checkbox" : "radio"}
                          name={item.multiple ? undefined : name}
                          checked={answer.other}
                          onChange={(event) =>
                            setOther(questionIndex, event.target.checked)
                          }
                        />
                        <span className="question-dock__option-label">
                          {t("questionDock.other")}
                        </span>
                      </label>
                      <input
                        type="text"
                        className="question-dock__other-input"
                        value={answer.text}
                        placeholder={t("questionDock.otherPlaceholder")}
                        aria-label={t("questionDock.otherPlaceholder")}
                        onChange={(event) =>
                          typeOther(questionIndex, event.target.value)
                        }
                        onKeyDown={handleOtherKey}
                      />
                    </div>
                  </div>
                </fieldset>
              </div>
            );
          })}
        </div>
        <div className="question-dock__foot">
          <Button
            variant="primary"
            disabled={!canSend}
            onClick={() => void send()}
          >
            {t("questionDock.send")}
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              setClosedByUser(true);
              setOpenedFromBadge(false);
            }}
          >
            {t("questionDock.close")}
          </Button>
        </div>
      </div>
    </div>
  );
}
