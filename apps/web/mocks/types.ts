// Prototype fixture types. D2/D3 extend these as the screens need more fields.

export type User = {
  id: string;
  name: string;
  email: string;
  role: "owner" | "admin" | "editor" | "viewer";
};

export type Workspace = {
  id: string;
  name: string;
  overQuota: boolean;
};

export type Brand = {
  id: string;
  workspaceId: string;
  name: string;
  vertical: string; // open taxonomy (FR-B4)
};
