#!/usr/bin/env python3
import pygame
import rospy
from std_msgs.msg import String


class ControlNode(object):
    """Reads the arrow keys and publishes RIGHT / LEFT / UP / DOWN on
    /keyboard_control (std_msgs/String). It does nothing else."""

    KEY_COMMANDS = (
        (pygame.K_RIGHT, 'RIGHT'),
        (pygame.K_LEFT, 'LEFT'),
        (pygame.K_UP, 'UP'),
        (pygame.K_DOWN, 'DOWN'),
    )

    def __init__(self):
        rospy.init_node('control_node')
        self._pub = rospy.Publisher('/keyboard_control', String, queue_size=10)
        self._rate = rospy.Rate(30)  # 30 commands per second while a key is held

        pygame.init()
        self._screen = pygame.display.set_mode((380, 150))
        pygame.display.set_caption('Control node')
        self._font = pygame.font.SysFont(None, 28)
        self._small = pygame.font.SysFont(None, 22)
        self._last_active = []
        rospy.loginfo('control_node started. Click the Control window and '
                      'use the arrow keys.')

    def _draw(self, active):
        self._screen.fill((28, 20, 18))
        title = self._font.render('CONTROL NODE', True, (252, 204, 64))
        hint = self._small.render('Click here, then use the arrow keys',
                                  True, (248, 236, 205))
        shown = self._font.render(' + '.join(active) if active else '-',
                                  True, (200, 130, 245))
        self._screen.blit(title, (20, 15))
        self._screen.blit(hint, (20, 55))
        self._screen.blit(shown, (20, 95))
        pygame.display.flip()

    def main(self):
        while not rospy.is_shutdown():
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    rospy.signal_shutdown('Control window closed')
            pressed = pygame.key.get_pressed()
            active = []
            for key, command in self.KEY_COMMANDS:
                if pressed[key]:
                    self._pub.publish(String(data=command))
                    active.append(command)
            if active and active != self._last_active:
                rospy.loginfo('Command sent: %s', ' + '.join(active))
            self._last_active = active
            self._draw(active)
            self._rate.sleep()
        pygame.quit()


if __name__ == '__main__':
    try:
        node = ControlNode()
        node.main()
    except rospy.ROSInterruptException:
        pass
