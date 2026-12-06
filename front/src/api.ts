const TOKEN_KEY = "trdr.token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (token: string) => localStorage.setItem(TOKEN_KEY, token);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Appel JSON à l'API, avec le jeton s'il existe. Lève une ApiError si la réponse n'est pas 2xx. */
export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(path, { method: init.method ?? "GET", headers, body: JSON.stringify(init.body) });
  } catch {
    throw new ApiError(0, "Serveur injoignable");
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* réponse sans JSON */
    }
    throw new ApiError(response.status, typeof detail === "string" ? detail : `Erreur ${response.status}`);
  }
  return response.json();
}

export const errorMessage = (error: unknown) => (error instanceof Error ? error.message : "Erreur inattendue");
