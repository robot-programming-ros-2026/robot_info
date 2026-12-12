#!/usr/bin/env python3
import rospy
from std_msgs.msg import Int64
from robotinfo_msgs.msg import GameUserMsg
from robotinfo_msgs.srv import GetUserScore


class ResultGameNode(object):
    """Collects the player data and the final score, shows the final message
    and asks game_node for the score percentage (service /user_score)."""

    def __init__(self):
        rospy.init_node('result_game_node')
        self._user = None
        self._final_score = None
        self._reported = True
        self._sub_user = rospy.Subscriber('/user_information', GameUserMsg,
                                          self.user_callback, queue_size=10)
        self._sub_result = rospy.Subscriber('/result_information', Int64,
                                            self.result_callback, queue_size=10)
        self._rate = rospy.Rate(10)
        rospy.loginfo('result_game_node started.')

    def user_callback(self, msg):
        self._user = msg
        rospy.loginfo('Player received: %s (%s)', msg.name, msg.username)

    def result_callback(self, msg):
        self._final_score = msg.data
        self._reported = False

    def _report(self):
        """Final message + service client call."""
        username = self._user.username
        rospy.loginfo('=== GAME OVER === Player: %s (%s) | Final score: %d',
                      self._user.name, username, self._final_score)
        try:
            rospy.wait_for_service('/user_score', timeout=5.0)
            ask_score = rospy.ServiceProxy('/user_score', GetUserScore)
            response = ask_score(username)
        except (rospy.ROSException, rospy.ServiceException) as error:
            rospy.logerr('Could not call /user_score: %s', error)
            return
        if response.score < 0:
            rospy.logwarn('/user_score: unknown user "%s".', username)
        else:
            rospy.loginfo('Score percentage of %s: %d %%', username,
                          response.score)

    def main(self):
        while not rospy.is_shutdown():
            if not self._reported and self._user is not None:
                self._reported = True
                self._report()
            self._rate.sleep()


if __name__ == '__main__':
    try:
        node = ResultGameNode()
        node.main()
    except rospy.ROSInterruptException:
        pass
