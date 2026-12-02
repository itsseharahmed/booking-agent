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
};

export type AppointmentService = {
  id: number;
  name: string;
  description: string | null;
};

export type ClinicKnowledge = {
  clinic_id: number;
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

export const patientApi = {
  appointments: (fetcher: AuthenticatedFetch) =>
    getJson<Appointment[]>(fetcher, "/appointments"),

  clinics: (fetcher: AuthenticatedFetch) =>
    getJson<Clinic[]>(fetcher, "/clinics?active_only=true"),

  services: (fetcher: AuthenticatedFetch) =>
    getJson<AppointmentService[]>(
      fetcher,
      "/services?active_only=true",
    ),

  clinicKnowledge: (fetcher: AuthenticatedFetch, clinicId: number) =>
    getJson<ClinicKnowledge>(
      fetcher,
      `/clinics/${clinicId}/knowledge`,
    ),
};