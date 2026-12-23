Feature: Starting a cheap session
  lean.py run starts Claude Code with the cheap settings and passes on everything else.

  Background:
    Given a project with a source file, a test for it and its own notes

  Scenario: The cheap settings
    When I run a session with "-p hello --model sonnet"
    Then Claude Code gets "--effort low -p hello --model sonnet"
    And the prompt cache is set to 5 minutes

  Scenario: Three tools
    When I run a session with "--three-tools -p hello"
    Then Claude Code gets "--tools Bash,Read,Edit --effort low -p hello"

  Scenario: Claude Code's own instructions are never replaced
    When I run a session with "--three-tools -p hello"
    Then Claude Code does not get "--system-prompt"

  Scenario: The result of the session is passed on
    Given Claude Code will end with code 3
    When I run a session with "-p hello"
    Then it ends with code 3

  Scenario: Claude Code is not installed
    Given Claude Code is not installed
    When I run a session with "-p hello"
    Then it stops and says "claude command was not found"
