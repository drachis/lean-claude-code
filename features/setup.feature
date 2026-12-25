Feature: Setting up a project
  A project gets a smaller, cheaper session, and keeps everything that was there.

  Background:
    Given a project with a source file, a test for it and its own notes

  Scenario: The first setup
    When I run setup
    Then the tools a small change does not need are denied
    And CLAUDE.md says "tests/test_upload.py" covers "src/upload.py"
    And CLAUDE.md still has the project's own notes
    And the trail hooks are installed

  Scenario: Git's own folder is left to git
    When I run setup
    Then nothing in the .git folder has changed
    And .gitignore leaves out ".claude/settings.local.json"

  Scenario: Running it again changes nothing
    Given I have run setup
    When I run setup
    Then no file it writes has changed

  Scenario: Rules, hooks and settings that were there stay
    Given the project's settings have a model, a deny rule and a hook of its own
    When I run setup
    Then the model, the deny rule and the hook are still there

  Scenario: Leaving a tool on
    When I run setup with "--keep Skill,ToolSearch"
    Then "Skill" and "ToolSearch" are not denied

  Scenario: A project with an engine's MCP server
    Given the project has an MCP server of its own
    When I run setup
    Then "ToolSearch" and "ToolSearch" are not denied
    And the project's MCP server is still there

  Scenario: Only for me
    When I run setup with "--local"
    Then the project's shared settings do not exist
    And the tools a small change does not need are denied for me

  Scenario: Looking first
    When I run setup with "--dry-run"
    Then it shows the test list
    And nothing in the project has changed

  Scenario Outline: Settings that cannot be read are left alone
    Given "<file>" is not valid JSON
    When I run setup
    Then it stops and names "<file>"
    And nothing in the project has changed

    Examples:
      | file                        |
      | .claude/settings.json       |
      | .claude/settings.local.json |

  Scenario: A folder that is not a git project
    Given the project is not under git
    When I run setup
    Then it stops and says "not the top folder of a git project"

  Scenario: Turning trails off
    Given I have run setup
    When I run setup with "--no-trails"
    Then no trail hook is installed

  Scenario: A project with no commits yet
    Given the project has no commits
    When I run setup
    Then the trail hooks are installed

  Scenario: Notes with Windows line endings keep them
    Given the project's notes have Windows line endings
    When I run setup
    Then every line of CLAUDE.md has a Windows line ending

  Scenario Outline: Which tests are listed for a file
    Given a source file "<source>"
    And a test file "tests/test_more.py" that says "<text>"
    When I run setup
    Then "tests/test_more.py" <listed> for "<source>"

    Examples:
      | source            | text                 | listed        |
      | src/board_ui.py   | var b = BoardUI.new  | is listed     |
      | src/board_ui.py   | import board_ui      | is listed     |
      | src/board_ui.py   | the board is empty   | is not listed |
      | src/reload.py     | preloaded assets     | is not listed |
      | src/ui.py         | the ui is fine       | is not listed |
      | src/ui.py         | open src/ui.py       | is listed     |

  Scenario: The test list stays small
    Given 100 source files, each with a test
    When I run setup
    Then CLAUDE.md lists 80 files and says how many it left out
