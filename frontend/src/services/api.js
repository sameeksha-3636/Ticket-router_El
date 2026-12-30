import axios from "axios";

const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");

const api = axios.create({
  baseURL: rawBaseUrl || undefined,
  timeout: 60000,
  headers: {
    "Content-Type": "application/json",
  },
});

const RETRYABLE_STATUSES = new Set([502, 503, 504]);
const MAX_GET_RETRIES = 2;

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error?.config;
    const method = (config?.method || "").toLowerCase();
    const status = error?.response?.status;
    const isTransient =
      RETRYABLE_STATUSES.has(status) ||
      error?.code === "ECONNABORTED" ||
      error?.code === "ERR_NETWORK";

    if (config && method === "get" && isTransient) {
      config.__retryCount = (config.__retryCount || 0) + 1;
      if (config.__retryCount <= MAX_GET_RETRIES) {
        const delayMs = config.__retryCount * 1500;
        await new Promise((resolve) => setTimeout(resolve, delayMs));
        return api(config);
      }
    }

    return Promise.reject(error);
  }
);

export function formatApiError(err, fallback = "Unable to connect to TicketRouter API.") {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((item) => item?.msg || JSON.stringify(item))
      .join("; ");
  }
  if (err?.code === "ECONNABORTED") {
    return "Request timed out while waking up the backend server. Please retry in a moment.";
  }
  if (err?.code === "ERR_NETWORK") {
    return "Network error: unable to reach the backend server. Please check that the API is running and try again.";
  }
  return err?.message || fallback;
}

export const getHealth = async () => {
  const response = await api.get("/health");
  return response.data;
};

export const getDashboardSummary = async () => {
  const response = await api.get("/api/reports/summary");
  return response.data;
};

export const getQueueReport = async () => {
  const response = await api.get("/api/reports/queues");
  return response.data;
};

export const getTickets = async (params = {}) => {
  const response = await api.get("/api/tickets", { params });
  return response.data;
};

export default api;

export const createTicket = async (ticket) => {
  const response = await api.post("/api/tickets", ticket);
  return response.data;
};
