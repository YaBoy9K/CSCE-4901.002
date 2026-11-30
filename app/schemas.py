from pydantic import BaseModel


class AssignmentIn(BaseModel):
    scenario_id: int
    student_name: str
    due_date: str | None = None


class AttemptIn(BaseModel):
    assignment_id: int


class SubmissionIn(BaseModel):
    root_cause: str
    fix_applied: str
