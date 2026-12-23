Feature: Measuring setups fairly
  Every setup does the same tasks on fresh copies, and no run can help another.

  Background:
    Given a project with a source file, a test for it and its own notes
    And a "lean" branch with the setup, without trails

  Scenario: Each setup gets what it should
    When I run the bench on one task with the setups "raw,notrails,lean,lean@fast,lean@max"
    Then "raw" ran without the deny list and without trails
    And "notrails" ran with the deny list and without trails
    And "lean" ran with the deny list and with trails
    And "lean@fast" also ran with low effort
    And "lean@max" also ran with only three tools

  Scenario: One run is not tipped off by another
    When I run the bench on one task with the setups "lean", twice
    Then no run was told where another went

  Scenario: The project itself is not touched
    When I run the bench on one task with the setups "raw,lean"
    Then nothing in the project has changed
    And no copies are left behind

  Scenario: Carrying on
    Given I have run the bench on one task with the setups "raw,lean"
    When I run the bench on one task with the setups "raw,lean"
    Then no new session is started

  Scenario: Stopping at a usage limit
    Given Claude Code has reached its limit
    When I run the bench on one task with the setups "raw,lean"
    Then it stops and says "Run the same command again to carry on"
    And no run counts as done

  Scenario: Trails that did not run are not measured
    Given Claude Code will not run the hooks
    When I run the bench on one task with the setups "lean"
    Then it stops and says "the trail hooks failed"
    And no run counts as done

  Scenario Outline: Whether a task was done
    Given Claude Code will answer "<answer>" and write "<text>" to "src/upload.py"
    When a task that needs <rule> is checked
    Then it <result>

    Examples:
      | answer        | text        | rule                                    | result |
      | src/upload.py |             | "upload.py" in the answer and no change | passes |
      | src/other.py  |             | "upload.py" in the answer and no change | fails  |
      | src/upload.py | RETRIES = 5 | "upload.py" in the answer and no change | fails  |
      | done          | RETRIES = 5 | "RETRIES = 5" in the file               | passes |
      | done          | RETRIES = 4 | "RETRIES = 5" in the file               | fails  |

  Scenario: Only the same work is compared
    Given "raw" finished tasks "a, big" and "lean" finished task "a" for 60% less
    When I ask for the report
    Then it compares only "a" and says -60%

  Scenario: Nothing in common
    Given "raw" finished tasks "a" and "lean" finished task "b" for 60% less
    When I ask for the report
    Then it says there is nothing fair to compare

  Scenario: The page shows the runs, and only the runs
    Given I have run the bench on one task with the setups "raw,lean"
    When I open the page
    Then it lists 2 finished runs
    And it does not hand out files from outside the runs

  Scenario: Every row of the replay tries the same commits
    Given a history of 60 commits
    When I replay the history
    Then every row tried the same number of commits

  Scenario: The replay does not peek
    Given a history where words are only shared with later commits
    When I replay the history
    Then the search has no hits
