export const AUTH_LOGIN_CONTENT = {
  workspace: {
    heading: "Inventory control, simplified.",
    description: "Manage products, inventory, sales, and reports in one workspace.",
    formHeading: "Welcome back",
    formSubtitle: "Sign in to continue",
    alternatePrompt: "Cashier terminal login?",
    alternateAction: "Go to cashier portal",
  },
  cashier: {
    label: "Cashier terminal",
    heading: "Fast checkout, secure access.",
    description: "Sign in to process sales, returns, and shifts.",
    formHeading: "Cashier Sign In",
    formSubtitle: "Enter your email, password, and cashier PIN.",
    alternatePrompt: "Need workspace access?",
    alternateAction: "Back to workspace login",
  },
} as const;
