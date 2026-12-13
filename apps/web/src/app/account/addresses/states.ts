import { GST_STATES } from "@/lib/gst-states";

/** The state picker's options, built on the server and passed to the form. */
export const STATE_OPTIONS = GST_STATES.map((state) => ({ value: state.code, label: state.name }));
