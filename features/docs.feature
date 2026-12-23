Feature: What the documents say is so
  A newcomer follows the README word for word, so its links, commands and examples are checked against the program.

  Scenario: Every link leads somewhere
    Then every link between the documents and to files here leads to something

  Scenario: Every document can be found from the README
    Then the README leads to every document

  Scenario Outline: The examples of a game's description work as they stand
    Given a small game with two systems, a level file and a scene
    And the example files of "<document>" are in it
    When the check runs
    Then the description is right

    Examples:
      | document     |
      | README.md    |
      | docs/game.md |

  Scenario: The README's promise holds for its own example
    Given a small game with two systems, a level file and a scene
    And the example files of "docs/game.md" are in it
    When the session asks about "the exit is hard to see"
    Then the first line it is told is "door_opens: The door slides open and the way on lights up"
    And it is told "to get there: hold right for 3 seconds from the start"
    And it is told "tuned by timing fade.length"
    And it is told "lives in core/door.gd"

  Scenario: Every option shown is one the program takes
    Then every option of lean.py, game.py and bot.py in the documents exists

  Scenario: The install commands name what this repo offers
    Then the install commands match the plugin and its marketplace
    And every slash command in the documents is a skill of the plugin

  Scenario: The tools are the ones the documents name
    Given a small game with two systems, a level file and a scene
    And the example files of "docs/game.md" are in it
    Then the server's tools are the ones "docs/game.md" names

  Scenario: The README's figures are in the full numbers
    Then every percentage and price in the README is also in the documents
