/**
 * Centralized frontend environment configuration.
 * Reads Vite `import.meta.env` variables with safe defaults.
 */
export const env = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') || '',
  appName: (import.meta.env.VITE_APP_NAME as string | undefined) || 'Kharcha Khata',
  defaultCountryCode: (import.meta.env.VITE_DEFAULT_COUNTRY_CODE as string | undefined) || '+91',
  defaultLanguage: (import.meta.env.VITE_DEFAULT_LANGUAGE as string | undefined) || 'en',
} as const;
