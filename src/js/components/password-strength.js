/**
 * Password Strength & Confirm Password Alpine.js Component
 *
 * Registers a reusable `passwordStrength` Alpine component that provides:
 * - Real-time password strength feedback (Weak / Fair / Good / Strong)
 * - Visual strength bar with accessible colour coding
 * - Requirement checklist (length, uppercase, lowercase, digit, special char)
 * - Copy-to-clipboard for the generated / typed password
 * - Confirm-password match indicator
 *
 * Safe to load on every page — the component only activates where
 * `x-data="passwordStrength"` is present in the markup.
 */
export default function initPasswordStrength(Alpine) {
  Alpine.data("passwordStrength", () => ({
    password: "",
    confirmPassword: "",
    showPassword: false,
    showConfirm: false,
    copied: false,

    /* ---- Strength helpers ---- */
    get requirements() {
      return [
        { label: "At least 8 characters", met: this.password.length >= 8 },
        { label: "Uppercase letter", met: /[A-Z]/.test(this.password) },
        { label: "Lowercase letter", met: /[a-z]/.test(this.password) },
        { label: "Number", met: /\d/.test(this.password) },
        {
          label: "Special character (!@#$...)",
          met: /[^A-Za-z0-9]/.test(this.password),
        },
      ];
    },

    get score() {
      return this.requirements.filter((r) => r.met).length;
    },

    get strengthLevel() {
      if (this.password.length === 0) return "";
      if (this.score <= 2) return "Weak";
      if (this.score === 3) return "Fair";
      if (this.score === 4) return "Good";
      return "Strong";
    },

    get strengthColor() {
      const map = {
        Weak: "bg-error-500",
        Fair: "bg-warning-500",
        Good: "bg-blue-light-500",
        Strong: "bg-success-500",
      };
      return map[this.strengthLevel] || "bg-gray-200";
    },

    get strengthTextColor() {
      const map = {
        Weak: "text-error-500",
        Fair: "text-warning-500",
        Good: "text-blue-light-500",
        Strong: "text-success-500",
      };
      return map[this.strengthLevel] || "text-gray-400";
    },

    /** Width percentage for each of the 4 bar segments */
    barActive(index) {
      // index 0-3; segment is active when score exceeds threshold
      const thresholds = [1, 3, 4, 5]; // Weak, Fair, Good, Strong
      return this.score >= thresholds[index];
    },

    barColor(index) {
      const colors = [
        "bg-error-500",
        "bg-warning-500",
        "bg-blue-light-500",
        "bg-success-500",
      ];
      return this.barActive(index)
        ? colors[index]
        : "bg-gray-200 dark:bg-gray-700";
    },

    /* ---- Confirm password ---- */
    get confirmMatch() {
      if (this.confirmPassword.length === 0) return null;
      return this.password === this.confirmPassword;
    },

    get confirmMessage() {
      if (this.confirmPassword.length === 0) return "";
      return this.confirmMatch ? "Passwords match" : "Passwords do not match";
    },

    /* ---- Copy to clipboard ---- */
    copyPassword() {
      if (!this.password) return;
      navigator.clipboard.writeText(this.password).then(() => {
        this.copied = true;
        setTimeout(() => (this.copied = false), 2000);
      });
    },
  }));
}
