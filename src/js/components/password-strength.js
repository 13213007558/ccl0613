/**
 * Reusable Alpine.js component for a password field with a live strength
 * meter and a matching "confirm password" field.
 *
 * Register once (see src/js/index.js):
 *   Alpine.data("passwordStrength", passwordStrength);
 *
 * Then drop the markup anywhere with `x-data="passwordStrength"`. The factory
 * only exposes reactive state and getters, so pages that do not use it are
 * never affected.
 */
export default function passwordStrength() {
  return {
    password: "",
    confirm: "",
    showPassword: false,
    showConfirm: false,

    // Individual requirements, used both for scoring and the checklist hints.
    get hasLength() {
      return this.password.length >= 8;
    },
    get hasNumber() {
      return /\d/.test(this.password);
    },
    get hasMixedCase() {
      return /[a-z]/.test(this.password) && /[A-Z]/.test(this.password);
    },
    get hasSpecial() {
      return /[^A-Za-z0-9]/.test(this.password);
    },

    // 0 (empty) to 4 (all requirements met).
    get level() {
      if (!this.password) {
        return 0;
      }
      return [
        this.hasLength,
        this.hasNumber,
        this.hasMixedCase,
        this.hasSpecial,
      ].filter(Boolean).length;
    },
    get label() {
      return ["", "Weak", "Fair", "Good", "Strong"][this.level];
    },

    // "empty" until the confirm field is touched, then "match" / "mismatch".
    get confirmState() {
      if (!this.confirm) {
        return "empty";
      }
      return this.confirm === this.password ? "match" : "mismatch";
    },
  };
}
