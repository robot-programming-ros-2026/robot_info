#!/usr/bin/env python3
import rospy
from robotinfo_msgs.msg import GameUserMsg
from robotinfo_msgs.srv import SetGameDifficulty


class InfoUserNode(object):
    """Asks the player for their data and publishes it on /user_information."""

    LEVELS = ('easy', 'medium', 'hard')

    def __init__(self):
        rospy.init_node('info_user_node')
        # latch=True: late subscribers (game_node, result_game_node) still
        # receive the last message published.
        self._pub = rospy.Publisher('/user_information', GameUserMsg,
                                    queue_size=10, latch=True)
        self._name = ''
        self._username = ''
        self._age = 0
        rospy.loginfo('info_user_node started.')

    # ---------- input + validation ----------
    def _ask_name(self):
        while not rospy.is_shutdown():
            value = input('Full name: ').strip()
            letters_only = value.replace(' ', '').replace('-', '').replace("'", '')
            if len(value) >= 2 and letters_only.isalpha():
                return value
            print('  Invalid name: use letters and spaces only (min. 2 chars).')

    def _ask_username(self):
        while not rospy.is_shutdown():
            value = input('Username (3-15 letters, numbers or _): ').strip()
            if 3 <= len(value) <= 15 and value.replace('_', '').isalnum():
                return value
            print('  Invalid username.')

    def _ask_age(self):
        while not rospy.is_shutdown():
            value = input('Age: ').strip()
            if value.isdecimal() and 1 <= int(value) <= 120:
                return int(value)
            print('  Invalid age: enter a whole number between 1 and 120.')

    def _ask_difficulty(self):
        while not rospy.is_shutdown():
            value = input('Difficulty (easy / medium / hard): ').strip().lower()
            if value in self.LEVELS:
                return value
            print('  Choose one of: easy, medium, hard.')

    # ---------- ROS ----------
    def _publish_user(self):
        msg = GameUserMsg()
        msg.name = self._name
        msg.username = self._username
        msg.age = self._age
        self._pub.publish(msg)
        rospy.loginfo('User information published: %s (%s, %d years old).',
                      self._name, self._username, self._age)

    def _send_difficulty(self, level):
        try:
            rospy.wait_for_service('/difficulty', timeout=10.0)
            call = rospy.ServiceProxy('/difficulty', SetGameDifficulty)
            response = call(level)
        except (rospy.ROSException, rospy.ServiceException) as error:
            rospy.logwarn('Could not call /difficulty: %s', error)
            return
        if response.success:
            rospy.loginfo('Difficulty set to "%s".', level)
        else:
            rospy.logwarn('Difficulty NOT changed: the game is not in phase1.')

    def main(self):
        print('\n=== PURPLE DODGER - player registration ===')
        self._name = self._ask_name()
        self._username = self._ask_username()
        self._age = self._ask_age()
        # The difficulty is sent BEFORE publishing the player data: game_node
        # does not leave phase1 until it receives the player, so the service
        # (only accepted in phase1) always arrives in time.
        self._send_difficulty(self._ask_difficulty())
        self._publish_user()
        print('\nDone! Now click the Control window and use the arrow keys.')
        # Keep the node (and its latched message) alive until shutdown.
        rospy.spin()


if __name__ == '__main__':
    try:
        node = InfoUserNode()
        node.main()
    except (rospy.ROSInterruptException, KeyboardInterrupt, EOFError):
        pass
