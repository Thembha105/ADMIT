// This file is the source for the Role type.

// CHANGED: role strings updated to match the backend exactly.
// "convenor" -> "convener", "committee" -> "committee_member" — see
// backend/app/models.py's UserRole enum. Previously these were spelled
// differently between frontend and backend, which worked by accident only
// because Login.tsx's old hybrid hack faked convener/committee logins
// entirely (no real backend role string ever reached this file). Now that
// Login.tsx calls the real backend for every role (see Login.tsx), the
// strings here MUST match what the backend actually returns, or every
// convener/committee login would silently fail every role check below.
export type Role = "admin" | "convener" | "committee_member";

// Permission helper functions 


// Only admins can import ASR spreadsheets
export const canImportASR = (role: Role | null): boolean => {
    return role === "admin";
};

// CHANGED: "committee" -> "committee_member"
// Committee members (and admins, for testing/oversight) can cast votes
export const canVote = (role: Role | null): boolean => {
    return role === "committee_member" 
};

// CHANGED: "convenor" -> "convener", "committee" -> "committee_member"
// Convenors (and admins) can make the final admission decision
export const canDecide = (role: Role | null): boolean => {
    return role === "convener" || role === "committee_member";
};

// CHANGED: "convenor" -> "convener", "committee" -> "committee_member"
export const canViewCriteria = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};

// CHANGED: "convenor" -> "convener"
export const canEditCriteria = (role: Role | null): boolean => {
    return role === "convener";
};

// CHANGED: "convenor" -> "convener", "committee" -> "committee_member"
export const canViewDecisions = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};