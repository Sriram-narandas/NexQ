import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./en.json";
import hi from "./hi.json";
import te from "./te.json";

void i18n.use(initReactI18next).init({
  resources: {
    EN: { translation: en },
    HI: { translation: hi },
    TE: { translation: te },
  },
  lng: "EN",
  fallbackLng: "EN",
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
