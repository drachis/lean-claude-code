Feature: Learning from a person who plays
  A person plays a level once. What came of it becomes a short list for sessions and for the playtester.

  Background:
    Given a recording in which the player waits at a door, pulls a lever and the door opens

  Scenario: A change is told with where the player stood and what they had pressed
    When the recording is read
    Then the list says "Door at [300, 0]: open False -> True; stood at [200, 0]; pressed interact 0.2 s before at [200, 0]"

  Scenario: Where the player waited is told
    When the recording is read
    Then the list says "waited longest at (100, 0) 3.0 s"

  Scenario: Walking is not an action, and a clock is not a change
    When the recording is read
    Then the list does not say "move_right"
    And the list does not say "seconds"

  Scenario: A recording cut off in the middle of a row can still be read
    Given its last row is cut off
    When the recording is read
    Then the list says "open False -> True"

  Scenario: The list goes into the game's repo, for moves to use
    When the recording is read
    Then ".game/shown/field.json" has the change of "open"
