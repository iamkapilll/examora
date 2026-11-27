# Grading engine

Grading runs on the server from the immutable attempt snapshot. It records per-answer grade
records and recalculates an examination result. Correct answers and explanatory material are
not part of a student attempt response.

## Automatic grading

Single-choice and true/false answers receive full marks for the correct answer and zero
otherwise. Multiple-choice grading compares the submitted set with the correct set and uses
the question's scoring rule; the server validates option ownership before comparing. Automatic
grades are recorded separately from student answers so the result can be recalculated
consistently after an administrator changes a manual grade.

Short-answer and long-answer questions remain pending manual grading. Submission creates a
pending result when any answer requires review; it does not guess a score from text.

## Manual grading

An administrator opens the grading queue, reviews the answer and question snapshot, records
marks within the question's available marks, and may add feedback. Grading is audited as
grade records, and recalculation combines automatic and manual awards. Invalid scores above
the available marks are rejected. A result is not student-visible until the administrator
publishes it.

## Publication and answer release

Publication makes the result, marks, pass status, and released feedback available to the
student. The configured pass threshold is used to compute pass/fail after grading is complete.
Correct answers and explanations are returned only after `answer_release_at` (or remain
omitted when no release time has arrived). Changing publication state is an explicit admin
action and does not expose another student's result.

## Analytics

The admin analytics endpoint summarizes attempts, completion, score distribution, and
question-level performance from stored attempts and grade records. Empty cohorts return empty
or nullable measurements rather than fabricated values. Analytics are read-only and do not
affect grading or proctoring decisions.
