Feature: Trails
  Where earlier work went is offered to later requests that sound like it. The model is asked for nothing.

  Background:
    Given a project with a source file, a test for it and its own notes
    And I have run setup

  Scenario: An edit is remembered for a similar request
    Given a session asked "Retry failed uploads five times" edited the function "send" in "src/upload.py"
    When a new session asks "Failed uploads should retry only twice"
    Then it is told of "src/upload.py:send"

  Scenario: A place found by a search and named in the answer is remembered
    Given a session asked "Which code sends uploads abroad?" searched "src/upload.py" and answered "src/upload.py:Sender::send"
    When a new session asks "Uploads sent abroad are slow"
    Then it is told of "src/upload.py:send"

  Scenario: A place the answer only guessed is not remembered
    Given a session asked "Which code sends uploads abroad?" searched "src/upload.py" and answered "src/upload.py, maybe src/lonely.py"
    Then the map does not have "src/lonely.py"

  Scenario: Past commits help the first session
    Given a commit "Archive expired invoices nightly" that changed "src/billing.py"
    When a new session asks "Expired invoices are missing"
    Then it is told of "src/billing.py"

  Scenario: A renamed file keeps its history
    Given a commit "Archive expired invoices nightly" that changed "src/billing.py"
    And a commit "Tidy" that renamed "src/billing.py" to "src/ledger.py"
    When a new session asks "Expired invoices are missing"
    Then it is told of "src/ledger.py"
    And it is not told of "src/billing.py"

  Scenario: A deleted file is not offered
    Given a commit "Archive expired invoices nightly" that changed "src/billing.py"
    And a commit "Drop it" that deleted "src/billing.py"
    When a new session asks "Expired invoices are missing"
    Then it is told nothing

  Scenario: History that was rewritten is read again
    Given a commit "Archive expired invoices nightly" that changed "src/billing.py"
    And a new session has asked "Expired invoices are missing"
    And that commit was replaced by "Rotate signing certificates" that changed "src/keys.py"
    When a new session asks "Which signing certificates rotate?"
    Then it is told of "src/keys.py"
    And the commits searched do not include "invoices"

  Scenario Outline: Off-topic requests get no hints
    When a new session asks "<request>"
    Then it is told nothing

    Examples:
      | request                        |
      | Thanks, that upload looks good |
      | Write a haiku about autumn     |
      | Commit and push it             |
      | ok                             |

  Scenario: Two sessions at once keep their own records
    Given session "a" asked "Retry failed uploads five times" and session "b" asked "Rename the lonely module header"
    When session "a" edits "src/upload.py" and session "b" edits "src/lonely.py", and both end
    Then the map has "src/upload.py" for "retry" but not for "lonely"
    And the map has "src/lonely.py" for "lonely" but not for "retry"

  Scenario: Many sessions ending together lose nothing
    When 6 sessions that each edited a file of their own end at the same moment
    Then the map has all 6 files

  Scenario: A session that ends while another is slowly writing waits for it
    Given another session is writing the map for 4 more seconds
    When 2 sessions that each edited a file of their own end at the same moment
    Then the map has all 2 files

  Scenario: A session cut off while writing does not stop the others for ever
    Given a session was cut off while writing the map
    When 2 sessions that each edited a file of their own end at the same moment
    Then the map has all 2 files

  Scenario: A full map still takes new places, and old ones fade
    Given the map holds 3 places, all used often half a year ago
    When a place is used for the first time today
    Then the map has it, and still holds 3 places

  Scenario: What I asked stays out of git
    Given a session asked "Retry failed uploads five times" edited the function "send" in "src/upload.py"
    When I add everything to git
    Then git has no map, no index and no settings with paths of this machine

  Scenario Outline: A hook that goes wrong does not stop the session
    Given <problem>
    When a new session asks "Failed uploads should retry only twice"
    Then the hook ends without an error for the session

    Examples:
      | problem                       |
      | the commit index is damaged   |
      | the trail settings are damaged |
      | the map is damaged            |

  Scenario: A project folder with a space in its name
    Given the project's folder has a space in its name
    And I have run setup
    And a session asked "Retry failed uploads five times" edited the function "send" in "src/upload.py"
    When a new session asks "Failed uploads should retry only twice"
    Then it is told of "src/upload.py:send"
