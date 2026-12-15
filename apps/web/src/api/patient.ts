export type AuthenticatedFetch = (
  input: string,
  init?: RequestInit,
) => Promise<Response>;

export type Appointment = {
  id: number;
  clinic_id: number;
  optometrist_id: number;
  service_id: number;
  start_at: string;
  end_at: string;
  appointment_price: string;
  status: "booked" | "cancelled";
  cancelled_at: string | null;
  // names from the server, so the page never has to show an id
  clinic_name?: string | null;
  optometrist_name?: string | null;
  service_name?: string | null;
};

export type Clinic = {
  id: number;
  name: string;
  address_line1: string;
  address_line2: string | null;
  city: string;
  province: string;
  postal_code: string;
  country: string;
  phone: string | null;
  timezone: string;
  is_active: boolean;
  appointment_price: string;
};

export type AppointmentService = {
  id: number;
  name: string;
  summary: string | null;
  description: string | null;
};

export type Optometrist = {
  id: number;
  first_name: string;
  last_name: string;
  license_number: string | null;
  is_active: boolean;
};

export type OptometristClinic = {
  optometrist_id: number;
  clinic_id: number;
};

export type WorkingSchedule = {
  id: number;
  optometrist_id: number;
  clinic_id: number;
  day_of_week: number;
  start_time: string;
  end_time: string;
  is_active: boolean;
};

export type ClinicKnowledge = {
  clinic_id: number;
  hours_info: string | null;
  insurance_info: string | null;
  parking_info: string | null;
  accessibility_info: string | null;
  appointment_policy: string | null;
  additional_info: string | null;
};

async function getJson<T>(
  fetcher: AuthenticatedFetch,
  path: string,
): Promise<T> {
  const response = await fetcher(path);

  if (!response.ok) {
    throw new Error(`Unable to load information (${response.status}).`);
  }

  return (await response.json()) as T;
}

async function getList<T>(
  fetcher: AuthenticatedFetch,
  path: string,
): Promise<T[]> {
  const data = await getJson<unknown>(fetcher, path);

  // a 200 response with an unexpected shape must not crash the page
  if (!Array.isArray(data)) {
    throw new Error("Received an unexpected response from the server.");
  }

  return data as T[];
}

export const patientApi = {
  appointments: (fetcher: AuthenticatedFetch) =>
    getList<Appointment>(fetcher, "/appointments"),

  clinics: (fetcher: AuthenticatedFetch) =>
    getList<Clinic>(fetcher, "/clinics?active_only=true"),

  services: (fetcher: AuthenticatedFetch) =>
    getList<AppointmentService>(fetcher, "/services?active_only=true"),

  clinicKnowledge: (fetcher: AuthenticatedFetch, clinicId: number) =>
    getJson<ClinicKnowledge>(fetcher, `/clinics/${clinicId}/knowledge`),
};