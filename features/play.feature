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

  Scenario: An import that was cut off is done again, not met with a dialog on the person's screen
    Given the game's import was cut off
    When the game is played with "1 look"
    Then Godot was asked to import it before playing

  Scenario: An import that rewrites files git tracks says so
    Given the game has not been imported
    And git tracks its "icon.svg.import"
    When the game is played with "1 look"
    Then the play report mentions "rewrote 1 files that git tracks"

  Scenario: A worktree takes over what the main copy has imported
    Given an explorer's worktree of the game
    When the game is played with "1 look"
    Then Godot was not asked to import it
    And the play report mentions "copied from"

  Scenario: A run can start in the part of the world it is about
    Given the game has a scene "desert/oasis.tscn"
    When the game is played from the scene "desert/oasis.tscn"
    Then the play report mentions "res://desert/oasis.tscn"

  Scenario: A scene that is not there is refused, with where one of that name is
    Given the game has a scene "desert/oasis.tscn"
    When the game is played from the scene "oasis.tscn"
    Then the play report mentions "no scene oasis.tscn in the project; there is desert/oasis.tscn"

  Scenario: Progress is kept between runs, apart from the player's own, until a fresh start
    When the game is played with "1 look"
    And the game is played with "1 look"
    Then the play report mentions "run 2"
    And Godot's user folder was inside the tool's own folder
    When the game is played afresh with "1 look"
    Then the play report mentions "run 1"

  Scenario: Several runs of one game at once, each with a save of its own
    When runs with the saves "north, south, sea" play at the same time
    Then all of them were running at one time
    And each save has seen 1 run
    And the window was told not to take the keyboard in every run
    And the game folder holds only what it did before

  Scenario: A run branches off from where another one got to
    Given the save "castle" has been played 2 times
    When the game is played with the save "tower", starting from "castle"
    Then the play report mentions "run 3"
    And the save "castle" has still seen 2 runs

  Scenario: Two runs cannot write in one save
    Given the save "main" is in use for 40 more seconds
    When the game is played with "1 look"
    Then the play report mentions "the save 'main' is in use"
    And the play report mentions "give this run a save of its own"

  Scenario: A run that was cut off does not keep its save for ever
    Given the save "main" was in use until 1 second ago
    When the game is played with "1 look"
    Then the play report mentions "run 1"

  Scenario: A game that was never imported is imported once, however many runs start
    Given the game has not been imported
    When runs with the saves "north, south, sea" play at the same time
    Then Godot was asked to import it one time

  Scenario: Agents of one session play at the same time through one server
    When two agents of a session play at once, with the saves "north" and "south"
    Then all of them were running at one time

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

  @godot
  Scenario: The game wakes up in the order of a normal start
    Given a project whose autoload says what it finds when it is ready
    When Godot starts it as a player would, and the tool plays it
    Then the autoload found the same both times

  @godot
  Scenario: The game's own controls are told, so that nobody has to guess them
    Given a project where "pull_lever" is the key "E" and "push_away" is the right mouse button
    When the game is played with "0.5 key E; 1 rightclick 40 40"
    Then the play report mentions "pull_lever: key E; push_away: rightclick"
    And the play report mentions "heard pull_lever"
    And the play report mentions "heard push_away"
