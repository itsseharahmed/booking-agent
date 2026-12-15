import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import ChatMessage from "./ChatMessage";

describe("ChatMessage", () => {
  it("renders available times as a formatted list", () => {
    render(
      <ChatMessage
        role="assistant"
        content={
          "### Available appointments\n\n" +
          "**November 16**\n\n" +
          "- 9:00 AM\n" +
          "- 10:20 AM\n"
        }
      />,
    );

    expect(
      screen.getByRole("heading", {
        name: "Available appointments",
      }),
    ).toBeInTheDocument();

    const list = screen.getByRole("list");

    expect(within(list).getByText("9:00 AM")).toBeInTheDocument();

    expect(within(list).getByText("10:20 AM")).toBeInTheDocument();
  });

  it("supports appointment tables", () => {
    render(
      <ChatMessage
        role="assistant"
        content={
          "| Date | Time |\n" + "| --- | --- |\n" + "| Nov 16 | 9:00 AM |"
        }
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Nov 16")).toBeInTheDocument();
  });

  it("does not interpret patient input as Markdown", () => {
    render(<ChatMessage role="patient" content="**I need an eye exam**" />);

    expect(screen.getByText("**I need an eye exam**")).toBeInTheDocument();
  });

  it("does not render raw HTML from the model", () => {
    const { container } = render(
      <ChatMessage
        role="assistant"
        content={'<script>alert("test")</script>'}
      />,
    );

    expect(container.querySelector("script")).toBeNull();
  });

  it("opens a page of the app in place", () => {
    render(
      <MemoryRouter>
        <ChatMessage
          role="assistant"
          content="You can cancel it on the [My appointments](/appointments) page."
        />
      </MemoryRouter>,
    );

    const link = screen.getByRole("link", { name: "My appointments" });

    expect(link).toHaveAttribute("href", "/appointments");
    expect(link).not.toHaveAttribute("target");
  });

  it("opens another site in a new tab", () => {
    render(
      <MemoryRouter>
        <ChatMessage
          role="assistant"
          content="See [the map](https://maps.example.com) or [this](//evil.example)."
        />
      </MemoryRouter>,
    );

    for (const name of ["the map", "this"]) {
      const link = screen.getByRole("link", { name });

      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
  });
});