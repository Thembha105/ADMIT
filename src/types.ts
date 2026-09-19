// This file is the source for the Role type.

// CHANGED: role strings updated to match the backend exactly.
// "convenor" -> "convener", "committee" -> "committee_member" — see
// backend/app/models.py's UserRole enum. .
export type Role = "admin" | "convener" | "committee_member";

// Permission helper functions 


// Only admins can import ASR spreadsheets
export const canImportASR = (role: Role | null): boolean => {
    return role === "admin";
};


// Committee members can cast votes
export const canVote = (role: Role | null): boolean => {
    return role === "committee_member" 
};

// Conveners and committee members can make the final admission decision
export const canDecide = (role: Role | null): boolean => {
    return role === "convener" || role === "committee_member";
};

export const canViewCriteria = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};

export const canEditCriteria = (role: Role | null): boolean => {
    return role === "convener";
};

export const canViewDecisions = (role: Role | null): boolean => {
    return role === "admin" || role === "convener" || role === "committee_member";
};