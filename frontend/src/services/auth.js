import { API_URL, apiGet, setToken } from "./api";

export async function login(email, password) {
  const body = new URLSearchParams();
  body.set("username", email);
  body.set("password", password);
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(data?.detail || "Login failed");
  }
  setToken(data.access_token);
  return data.user;
}

export function logout() {
  setToken(null);
}

export function fetchMe() {
  return apiGet("/auth/me");
}
