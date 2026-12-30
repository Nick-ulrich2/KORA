"use client";

import React from "react";
import toast from "react-hot-toast";
import Swal from "sweetalert2";
import { Bell } from "lucide-react";

/** Toasts réactifs Kora basés sur react-hot-toast (états loading -> success / error / alerte). */
export const koraToast = {
  success(message: string) {
    return toast.success(message, { className: "kora-toast kora-toast-ok" });
  },
  error(message: string) {
    return toast.error(message, { className: "kora-toast kora-toast-err", duration: 4600 });
  },
  info(message: string) {
    return toast(message, { className: "kora-toast kora-toast-info" });
  },
  loading(message: string) {
    return toast.loading(message, { className: "kora-toast kora-toast-loading" });
  },
  notification({
    title,
    message,
    actionLabel,
    onAction,
  }: {
    title: string;
    message: string;
    actionLabel: string;
    onAction: () => void;
  }) {
    return toast.custom(
      (t) =>
        React.createElement(
          "div",
          {
            className: `kora-notif-toast ${t.visible ? "is-in" : "is-out"}`,
            role: "status",
            "aria-live": "polite",
          },
          React.createElement(
            "span",
            { className: "kora-notif-toast-icon", "aria-hidden": true },
            React.createElement(Bell, { size: 17 })
          ),
          React.createElement(
            "div",
            { className: "kora-notif-toast-copy" },
            React.createElement("strong", null, title),
            React.createElement("span", null, message)
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "kora-notif-toast-btn",
              onClick: () => {
                toast.dismiss(t.id);
                onAction();
              },
            },
            actionLabel
          )
        ),
      { duration: 6000, position: "top-right" }
    );
  },
  dismiss(id?: string) {
    toast.dismiss(id);
  },
  promise<T>(
    promise: Promise<T>,
    messages: {
      loading: string;
      success: string | ((data: T) => string);
      error: string | ((err: unknown) => string);
    }
  ): Promise<T> {
    return toast.promise(
      promise,
      {
        loading: messages.loading,
        success: (val) =>
          typeof messages.success === "function" ? messages.success(val) : messages.success,
        error: (err) => {
          if (typeof messages.error === "function") return messages.error(err);
          return err instanceof Error && err.message ? err.message : messages.error;
        },
      },
      {
        className: "kora-toast",
        success: { className: "kora-toast kora-toast-ok", duration: 3200 },
        error: { className: "kora-toast kora-toast-err", duration: 4800 },
        loading: { className: "kora-toast kora-toast-loading" },
      }
    );
  },
};

export interface KoraConfirmOptions {
  title: string;
  text: string;
  confirmText: string;
  cancelText: string;
  danger?: boolean;
}

/** Dialogue de confirmation animé (SweetAlert2) aligné sur le thème sombre et clair de Kora. */
export async function koraConfirm({
  title,
  text,
  confirmText,
  cancelText,
  danger = false,
}: KoraConfirmOptions): Promise<boolean> {
  const result = await Swal.fire({
    title,
    text,
    showCancelButton: true,
    confirmButtonText: confirmText,
    cancelButtonText: cancelText,
    reverseButtons: true,
    buttonsStyling: false,
    focusCancel: danger,
    returnFocus: false,
    backdrop: "rgba(6, 9, 16, 0.56)",
    showClass: {
      popup: "kora-swal-show",
      backdrop: "kora-swal-backdrop-in",
    },
    hideClass: {
      popup: "kora-swal-hide",
      backdrop: "kora-swal-backdrop-out",
    },
    customClass: {
      popup: `kora-swal-popup${danger ? " is-danger" : ""}`,
      title: "kora-swal-title",
      htmlContainer: "kora-swal-text",
      actions: "kora-swal-actions",
      confirmButton: danger ? "kora-swal-confirm-danger" : "kora-swal-confirm",
      cancelButton: "kora-swal-cancel",
    },
  });
  return Boolean(result.isConfirmed);
}

export interface KoraInfoModalOptions {
  title: string;
  text: string;
  confirmText: string;
}

/** Dialogue d'information simple animé (SweetAlert2). */
export async function koraInfoModal({
  title,
  text,
  confirmText,
}: KoraInfoModalOptions): Promise<void> {
  await Swal.fire({
    title,
    text,
    confirmButtonText: confirmText,
    buttonsStyling: false,
    returnFocus: false,
    backdrop: "rgba(6, 9, 16, 0.56)",
    showClass: {
      popup: "kora-swal-show",
      backdrop: "kora-swal-backdrop-in",
    },
    hideClass: {
      popup: "kora-swal-hide",
      backdrop: "kora-swal-backdrop-out",
    },
    customClass: {
      popup: "kora-swal-popup",
      title: "kora-swal-title",
      htmlContainer: "kora-swal-text",
      actions: "kora-swal-actions",
      confirmButton: "kora-swal-confirm",
    },
  });
}
