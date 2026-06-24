import http from "./http";

export const listTags = async () => (await http.get("/tags")).data;
export const listTagRules = async () => (await http.get("/tag-rules")).data;
