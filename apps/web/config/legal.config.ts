/**
 * Legal configuration for SellerResolve
 * Production-bound prototype legal entity and compliance metadata.
 */

export interface LegalConfig {
  companyLegalName: string;
  companyName: string;
  brandName: string;
  registeredAddress: string;
  jurisdiction: string;
  jurisdictionCity: string;
  jurisdictionState: string;
  jurisdictionCountry: string;
  governingLaw: string;
  disputeResolutionCourts: string;
  grievanceOfficerName: string;
  grievanceOfficerEmail: string;
  grievanceOfficerPhone: string;
  grievanceOfficerAddress: string;
  supportEmail: string;
  privacyEmail: string;
  termsVersion: string;
  termsLastUpdated: string;
  privacyVersion: string;
  privacyLastUpdated: string;
  effectiveDate: string;
  lastUpdated: string;
  aiModelProvider: string;
  dataRetentionDays: number;
}

export const legalConfig: LegalConfig = {
  companyLegalName: "[REQUIRED: Registered Legal Entity Name]",
  companyName: "[REQUIRED: Operating Company Name]",
  brandName: "SellerResolve",
  registeredAddress: "[REQUIRED: Corporate Registered Office Address]",
  jurisdiction: "[REQUIRED: City, State, Country]",
  jurisdictionCity: "[REQUIRED: Jurisdiction City]",
  jurisdictionState: "[REQUIRED: Jurisdiction State]",
  jurisdictionCountry: "India",
  governingLaw: "Laws of the Republic of India",
  disputeResolutionCourts: "[REQUIRED: Competent Courts for Dispute Resolution]",
  grievanceOfficerName: "[REQUIRED: Designated Grievance Officer Name]",
  grievanceOfficerEmail: "[REQUIRED: grievance@yourdomain.com]",
  grievanceOfficerPhone: "[REQUIRED: +91 XX XXXX XXXX]",
  grievanceOfficerAddress: "[REQUIRED: Grievance Officer Physical Office Address]",
  supportEmail: "[REQUIRED: support@yourdomain.com]",
  privacyEmail: "[REQUIRED: privacy@yourdomain.com]",
  termsVersion: "1.0",
  termsLastUpdated: "[REQUIRED: Legal Review Date]",
  privacyVersion: "1.0",
  privacyLastUpdated: "[REQUIRED: Legal Review Date]",
  effectiveDate: "[REQUIRED: Effective Date]",
  lastUpdated: "[REQUIRED: Last Updated Date]",
  aiModelProvider: "Google LLC (Gemini API)",
  dataRetentionDays: 90,
};

export function isPlaceholder(val: string): boolean {
  return typeof val === "string" && (val.includes("[REQUIRED:") || val.includes("[PLACEHOLDER"));
}
