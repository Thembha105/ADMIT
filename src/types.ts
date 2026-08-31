// This file is the source for the Role type.

export type Role = "admin" | "convenor" | "committee";

// Permission helper functions 


// Only admins can import ASR spreadsheets
export const canImportASR = (role: Role | null): boolean => {
    return role === "admin";
};

// Committee members (and admins, for testing/oversight) can cast votes
export const canVote = (role: Role | null): boolean => {
    return role === "committee" 
};

// Convenors (and admins) can make the final admission decision
export const canDecide = (role: Role | null): boolean => {
    return role === "convenor" || role === "committee";
};