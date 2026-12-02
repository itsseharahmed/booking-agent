import { render, screen, within } from "@testing-library/react";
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

    expect(
      within(list).getByText("9:00 AM"),
    ).toBeInTheDocument();

    expect(
      within(list).getByText("10:20 AM"),
    ).toBeInTheDocument();
  });

  it("supports appointment tables", () => {
    render(
      <ChatMessage
        role="assistant"
        content={
          "| Date | Time |\n" +
          "| --- | --- |\n" +
          "| Nov 16 | 9:00 AM |"
        }
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Nov 16")).toBeInTheDocument();
  });

  it("does not interpret patient input as Markdown", () => {
    render(
      <ChatMessage
        role="patient"
        content="**I need an eye exam**"
      />,
    );

    expect(
      screen.getByText("**I need an eye exam**"),
    ).toBeInTheDocument();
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
});