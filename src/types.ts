// This file is the source for the Role type and the permission helpers the
// pages use to show or hide controls. The backend enforces the same rules
// (backend/app/services/user_service.py PERMISSIONS) — these only decide
// what the UI offers; they are not the security boundary.
export type Role = "admin" | "convener" | "committee_member";

// Only admins upload the ASR / marks spreadsheets (backend: import_data)
export const canImportASR = (role: Role | null): boolean => {
    return role === "admin";
};

// Only committee members vote on borderline applicants (backend: cast_vote)
export const canVote = (role: Role | null): boolean => {
    return role === "committee_member";
};

// CHANGED: only the convener records a final decision (backend:
// record_decision). This used to include committee members, who vote
// instead — the backend refuses them.
export const canDecide = (role: Role | null): boolean => {
    return role === "convener";
};

export const canViewCriteria = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};

// Only the convener sets thresholds and the course list (backend: set_criteria)
export const canEditCriteria = (role: Role | null): boolean => {
    return role === "convener";
};

export const canViewDecisions = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};

// ADDED: only admins generate the Decisions export for the faculty
// (backend: export_decisions)
export const canExportDecisions = (role: Role | null): boolean => {
    return role === "admin";
};

// The Marks screen — admin enters UCT marks, convener/committee enter
// CSC06 marks from transcripts (backend: enter_marks)
export const canEnterMarks = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};
