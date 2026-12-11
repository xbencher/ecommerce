"use client";

import { CsrfField, FormAlert, initialFormState, type FormState } from "@repo/auth/forms";
import { Button, cx, type ButtonVariant } from "@repo/ui";
import {
  startTransition,
  useActionState,
  useEffect,
  useRef,
  type SyntheticEvent,
  type ReactNode,
} from "react";

export type FormAction = (state: FormState, form: FormData) => Promise<FormState>;

export interface ActionFormProps {
  readonly action: FormAction;
  readonly csrf: string;
  readonly submitLabel: string;
  readonly children?: ReactNode;
  readonly variant?: ButtonVariant;
  readonly className?: string;
  /** Asked before submitting, for destructive actions. */
  readonly confirm?: string;
  /** Clear the fields after a successful submit (create forms). */
  readonly resetOnSuccess?: boolean;
}

/**
 * A Server Action form that keeps what the admin typed when a save is refused. React resets
 * forms submitted through `action`, so with JavaScript we submit in a transition instead;
 * without JavaScript the plain `action` still works.
 */
export function ActionForm({
  action,
  csrf,
  submitLabel,
  children,
  variant = "primary",
  className,
  confirm,
  resetOnSuccess = false,
}: ActionFormProps): ReactNode {
  const [state, formAction, pending] = useActionState(action, initialFormState);
  const formRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (resetOnSuccess && state.notice !== undefined) formRef.current?.reset();
  }, [resetOnSuccess, state]);

  function onSubmit(event: SyntheticEvent<HTMLFormElement, SubmitEvent>): void {
    event.preventDefault();
    if (confirm !== undefined && !window.confirm(confirm)) return;
    const data = new FormData(event.currentTarget);
    startTransition(() => {
      formAction(data);
    });
  }

  return (
    <form
      ref={formRef}
      action={formAction}
      onSubmit={onSubmit}
      className={cx("flex flex-col gap-5", className)}
      noValidate
    >
      <CsrfField token={csrf} />
      <FormAlert state={state} />
      {children}
      <div>
        <Button type="submit" variant={variant} loading={pending}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

export type { FormState };
