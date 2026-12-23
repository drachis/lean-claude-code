Feature: A session plays a Godot game: it presses things and sees pictures
  A stand-in takes Godot's place, so these run anywhere. Those tagged @godot need the real one and a demo project.

  Background:
    Given a Godot project folder with a stand-in for Godot

  Scenario: The steps are done and the run is ended
    When the game is played with "1 look; 2 click 640 380; 3 key Escape; 4 shot"
    Then the play report mentions "2 click 640.0 380.0"
    And the play report mentions "3 key Escape"
    And the play report mentions "window 1280x720"
    And 1 picture comes back
    And a quit was added after the last step

  Scenario: The game folder is left as it was and nothing of the tool is put in it
    When the game is played with "1 look"
    Then the window was told not to take the keyboard
    And the game folder holds only what it did before

  Scenario: A game with settings of its own to override keeps them
    Given the game has its own override.cfg
    When the game is played with "1 look"
    Then the play report mentions "left alone"
    And the game folder holds only what it did before

  Scenario: A game that was never imported is imported first
    Given the game has not been imported
    When the game is played with "1 look"
    Then Godot was asked to import it before playing

  Scenario: Progress is kept between runs, apart from the player's own, until a fresh start
    When the game is played with "1 look"
    And the game is played with "1 look"
    Then the play report mentions "run 2"
    And Godot's user folder was inside the tool's own folder
    When the game is played afresh with "1 look"
    Then the play report mentions "run 1"

  Scenario: One run of a game at a time
    Given another session is playing the game for 40 more seconds
    When the game is played with "1 look"
    Then the play report mentions "being played by another session"

  Scenario: A run that was cut off does not keep the game busy for ever
    Given another session was playing the game until 1 second ago
    When the game is played with "1 look"
    Then the play report mentions "run 1"

  Scenario: A session plays through the game's own MCP server
    When the session plays "1 look; 2 shot"
    Then it is told "window 1280x720"
    And it is shown 1 picture

  Scenario: What went wrong is said to the session
    When the session plays "1 jump"
    Then it is refused with "cannot read step line 1"

  Scenario: Only a Godot project offers it
    Given the folder has no project.godot
    Then the tools are "about, look, change, things"

  Scenario: The same error is told once
    Given the game prints the same engine error twice
    When the game is played with "1 look"
    Then the play report mentions "2 times: SCRIPT ERROR: Invalid call. at: _ready (res://main.gd:3)"

  Scenario: A game that does not end is stopped, with everything it started
    Given the game never ends
    When the game is played for at most 2 seconds with "1 look"
    Then the play report mentions "timed out"
    And nothing Godot started is still running
    And the game folder holds only what it did before

  Scenario Outline: A step line that cannot be read is named
    When the game is played with "1 look; <line>"
    Then playing is refused, mentioning "line 2: '<line>'"

    Examples:
      | line           |
      | 2 click 640    |
      | soon look      |
      | 2 jump         |
      | 2 move a b     |

  Scenario: A folder that is no Godot project is refused
    Given the folder has no project.godot
    When the game is played with "1 look"
    Then playing is refused, mentioning "no project.godot"

  Scenario: Godot that is not there is said
    Given GODOT names something that is not there
    When the game is played with "1 look"
    Then playing is refused, mentioning "Godot not found"

  Scenario: GODOT may name the folder that holds the program and its console twin
    Given GODOT names a folder with the program and a console twin
    Then the program is picked, not the twin

  @godot
  Scenario: The real Godot presses a button and takes pictures of the demo
    Given a copy of the demo "2d/dodge_the_creeps" that was never imported
    When the game is played with "1 look; 1 shot; 2 click 240 570; 3 look; 4.5 key Right 1; 6 shot"
    Then the play report mentions "Button \"Start\" at 240 570"
    And the play report mentions "4.5 key Right held 1.0 s"
    And the play report does not mention "ended before"
    And 2 pictures come back, each a different JPEG under 150 KB
    And nothing but what Godot writes was added to the game folder
