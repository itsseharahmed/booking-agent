import { useState } from "react";

type Props = {
  // what is being deleted, for the screen reader label
  name: string;
  disabled: boolean;
  onConfirm: () => void;
};

// a delete that needs a second click, so a stray click never deletes
export default function DeleteButton({ name, disabled, onConfirm }: Props) {
  const [confirming, setConfirming] = useState(false);

  if (!confirming) {
    return (
      <button
        type="button"
        disabled={disabled}
        aria-label={`Delete ${name}`}
        onClick={() => setConfirming(true)}
      >
        Delete
      </button>
    );
  }

  return (
    <>
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          setConfirming(false);
          onConfirm();
        }}
      >
        Confirm delete
      </button>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setConfirming(false)}
      >
        Keep
      </button>
    </>
  );
}
