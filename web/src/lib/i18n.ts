import { useState } from 'react'

/** Patient-facing text. Staff screens are English only in version 1. */
const en = {
  joinTitle: 'Join the queue',
  code: "Today's code",
  codeHelp: 'Shown on the screen at the clinic',
  name: 'Full name',
  dateOfBirth: 'Date of birth',
  onlyKnowAge: 'I only know the age',
  age: 'Age in years',
  gender: 'Gender',
  male: 'Male',
  female: 'Female',
  other: 'Other',
  place: 'Village or town',
  phone: 'Mobile number',
  optional: '(optional)',
  visitedBefore: 'Have you visited this clinic before?',
  yes: 'Yes',
  no: 'No',
  patientId: 'Patient ID, if you have it',
  patientIdHelp: 'Printed on your old prescription',
  submit: 'Get my token',
  submitting: 'Please wait…',
  closed: 'The clinic is not taking patients right now.',
  hoursToday: "Today's OPD hours",
  closedToday: 'Closed today',
  required: 'Required',
  badPhone: 'Enter a 10-digit mobile number',
  badDate: 'Check the date',
  badAge: 'Enter an age between 0 and 120',
  yourToken: 'Your token',
  aheadOfYou: (n: number) => (n === 1 ? '1 person ahead of you' : `${n} people ahead of you`),
  noOneAhead: 'No one is ahead of you',
  waiting: 'Please wait. The doctor will call you.',
  called: "It's your turn. Please go to the doctor.",
  in_visit: 'With the doctor',
  done: 'Your visit is complete.',
  goToNurse: 'The doctor is done. Please go to the nurse.',
  skipped: 'Please speak to the nurse.',
  missed: 'Your turn was missed. Please speak to the nurse.',
  cancelled: 'This token was cancelled.',
  expired: 'This token has expired.',
  nowWithDoctor: 'Now with the doctor',
  keepOpen: 'Keep this page open. It updates by itself.',
  alreadyJoined: 'You are already in the queue.',
  addFamilyMember: 'Add another family member',
  notFound: 'This link is not valid.',
}

type Strings = typeof en

const hi: Strings = {
  joinTitle: 'कतार में जुड़ें',
  code: 'आज का कोड',
  codeHelp: 'क्लिनिक की स्क्रीन पर दिखाया गया है',
  name: 'पूरा नाम',
  dateOfBirth: 'जन्म तिथि',
  onlyKnowAge: 'सिर्फ़ उम्र पता है',
  age: 'उम्र (साल में)',
  gender: 'लिंग',
  male: 'पुरुष',
  female: 'महिला',
  other: 'अन्य',
  place: 'गाँव या शहर',
  phone: 'मोबाइल नंबर',
  optional: '(वैकल्पिक)',
  visitedBefore: 'क्या आप पहले इस क्लिनिक में आ चुके हैं?',
  yes: 'हाँ',
  no: 'नहीं',
  patientId: 'मरीज़ आईडी, अगर आपके पास है',
  patientIdHelp: 'आपके पुराने पर्चे पर छपी है',
  submit: 'मेरा टोकन लें',
  submitting: 'कृपया प्रतीक्षा करें…',
  closed: 'क्लिनिक अभी मरीज़ों को नहीं ले रहा है।',
  hoursToday: 'आज का ओपीडी समय',
  closedToday: 'आज बंद है',
  required: 'ज़रूरी है',
  badPhone: '10 अंकों का मोबाइल नंबर डालें',
  badDate: 'तारीख़ जाँचें',
  badAge: '0 से 120 के बीच उम्र डालें',
  yourToken: 'आपका टोकन',
  aheadOfYou: (n: number) => `आपसे पहले ${n} लोग हैं`,
  noOneAhead: 'आपसे पहले कोई नहीं है',
  waiting: 'कृपया प्रतीक्षा करें। डॉक्टर आपको बुलाएँगे।',
  called: 'आपकी बारी है। कृपया डॉक्टर के पास जाएँ।',
  in_visit: 'डॉक्टर के पास',
  done: 'आपकी जाँच पूरी हो गई है।',
  goToNurse: 'डॉक्टर ने देख लिया है। कृपया नर्स के पास जाएँ।',
  skipped: 'कृपया नर्स से बात करें।',
  missed: 'आपकी बारी निकल गई। कृपया नर्स से बात करें।',
  cancelled: 'यह टोकन रद्द कर दिया गया है।',
  expired: 'इस टोकन की समय-सीमा समाप्त हो गई है।',
  nowWithDoctor: 'अभी डॉक्टर के पास',
  keepOpen: 'यह पेज खुला रखें। यह अपने आप अपडेट होता है।',
  alreadyJoined: 'आप पहले से कतार में हैं।',
  addFamilyMember: 'परिवार के किसी और सदस्य को जोड़ें',
  notFound: 'यह लिंक सही नहीं है।',
}

export type Lang = 'en' | 'hi'
export const strings: Record<Lang, Strings> = { en, hi }
export type { Strings }

const STORAGE_KEY = 'opdly.lang'

/** The patient's chosen language, remembered on their phone. */
export function useLang(): [Lang, (lang: Lang) => void, Strings] {
  const [lang, setLangState] = useState<Lang>(() =>
    localStorage.getItem(STORAGE_KEY) === 'hi' ? 'hi' : 'en',
  )
  const setLang = (next: Lang) => {
    localStorage.setItem(STORAGE_KEY, next)
    setLangState(next)
  }
  return [lang, setLang, strings[lang]]
}
